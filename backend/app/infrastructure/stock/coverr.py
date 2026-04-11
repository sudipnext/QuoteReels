import requests
from typing import Optional, Dict, Any, Union
from functools import wraps
import logging
from app.core.config import Config

class CoverrAPIError(Exception):
    """Custom exception for Coverr API errors"""
    pass

class CoverrAPI:
    BASE_URL = "https://api.coverr.co"
    
    def __init__(self):
        """Initialize the CoverrAPI client"""
        self.api_key = Config.COVERR_API_KEY
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        self.session = requests.Session()
        self.session.headers.update(self.headers)

    def _make_request(
        self, 
        endpoint: str, 
        method: str = "GET", 
        params: Optional[Dict] = None,
        **kwargs
    ) -> Union[Dict, Any]:
        """
        Generic request handler for Coverr API
        
        Args:
            endpoint: API endpoint to call
            method: HTTP method (GET, POST, etc.)
            params: Query parameters
            **kwargs: Additional arguments to pass to requests
            
        Returns:
            JSON response from API
            
        Raises:
            CoverrAPIError: If API request fails
        """
        try:
            url = f"{self.BASE_URL}/{endpoint.lstrip('/')}"
            response = self.session.request(
                method=method,
                url=url,
                params=params,
                **kwargs
            )
            response.raise_for_status()
            return response.json()
            
        except requests.exceptions.RequestException as e:
            logging.error(f"Coverr API error: {str(e)}")
            raise CoverrAPIError(f"Failed to fetch data: {str(e)}")

    def get_video_all_categories(self) -> Dict:
        """
        Fetch all available video categories
        
        Returns:
            Dict containing category information
        """
        return self._make_request("categories")

    def get_video(self, category: str) -> Dict:
        """
        Fetch videos for a specific category
        
        Args:
            category: Category ID or slug
            
        Returns:
            Dict containing video information
        """
        return self._make_request(f"categories/{category}/videos", params={"urls": "true"})

import logging
import random
import re
from typing import Dict, List, Optional

from app.infrastructure.llm.gemini import GeminiAPI

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


"""
This analyzer should be able to get the random quote USING THE GEMINI and then with that text along with it should call the coverr api to get the all video categories and then it should try to match the category description with the quote and then make sense of the category and then call the gemini api to compare and give me the proper video category and then it should finally call the coverr api video api to get the video download url and then return the video url.
"""


class CoverrAnalyzer:
    def __init__(self):
        self.gemini = GeminiAPI()
        self.coverr = CoverrAPI()

    def _extract_minimal_info(self, category: Dict) -> Dict:
        """Extract only name, tags, and id from a category"""
        return {
            "name": category.get("name", ""),
            "tags": category.get("tags", []),
            "id": category.get("id", ""),
        }

    def _extract_category_info(self, categories: List[Dict]) -> List[Dict]:
        """
        Extract relevant category information including subcategories
        Returns list of dicts with name, tags, and id for both categories and subcategories
        """
        processed_categories = []
        for category in categories:
            cat_info = self._extract_minimal_info(category)
            processed_categories.append(cat_info)

            subcategories = category.get("subcategories", [])
            for subcat in subcategories:
                subcat_info = self._extract_minimal_info(subcat)
                processed_categories.append(subcat_info)

        return processed_categories

    def _extract_video_urls(self, video_data: Dict) -> Optional[Dict[str, str]]:
        """Extract and validate video URLs"""
        try:
            urls = video_data.get("urls", {})
            if not urls:
                return None

            extracted_urls = {
                "high_quality": urls.get("mp4_download"),
                "standard": urls.get("mp4"),
                "preview": urls.get("mp4_preview"),
            }

            if not any(extracted_urls.values()):
                logger.error("No valid URLs found in video data")
                return None

            return extracted_urls

        except Exception as e:
            logger.error(f"Error extracting video URLs: {e}")
            return None

    def _get_category_videos(self, category_id: str) -> Optional[Dict]:
        """Helper method to get videos for a category with error handling"""
        try:
            videos = self.coverr.get_video(category_id)
            if not videos or "hits" not in videos or not videos["hits"]:
                logger.warning(f"No videos found for category ID: {category_id}")
                return None
            return videos
        except Exception as e:
            logger.error(f"Error fetching videos for category {category_id}: {e}")
            return None

    @staticmethod
    def _normalize_llm_id(raw: str) -> str:
        """Trim formatting; category id must match Coverr exactly (model-only path, no fuzzy match)."""
        s = (raw or "").strip()
        if not s:
            return ""
        if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
            s = s[1:-1].strip()
        s = s.splitlines()[0].strip()
        s = re.sub(r"^\*+\s*|\s*\*+$", "", s).strip()
        lower = s.lower()
        for prefix in ("id:", "category_id:", "category id:", "answer:", "result:"):
            if lower.startswith(prefix):
                s = s[len(prefix) :].strip()
                lower = s.lower()
                break
        return s.strip().rstrip(".,;:")

    def _llm_pick_category_id(self, quote: str, processed_categories: List[Dict]) -> str:
        """Ask the configured LLM to return exactly one Coverr category id."""
        valid = [c for c in processed_categories if c.get("id")]
        lines = "\n".join(
            f"- {c['id']}: {c.get('name', '')}"
            for c in sorted(valid, key=lambda x: (x.get("name") or "").lower())
        )
        prompt = f"""Quote: "{quote}"

Choose exactly ONE Coverr video category that best fits this quote for a background clip.

Valid category ids (reply with ONLY the id string on the left of the colon, nothing else — no name, no punctuation, no explanation):

{lines}"""

        return self.gemini.analyze_content(prompt)

    def get_video_url(self, quote: str) -> Dict[str, str]:
        """Get most relevant video URLs for the given quote"""
        try:
            hint = (quote or "").replace("\n", " ").strip()[:120]
            logger.info("Coverr stock: start visual_hint=%r", hint)
            categories = self.coverr.get_video_all_categories()
            raw_hits = categories.get("hits", []) if isinstance(categories, dict) else []
            logger.info("Coverr stock: loaded %d categories", len(raw_hits))
            processed_categories = self._extract_category_info(raw_hits)
            valid_ids = {c["id"] for c in processed_categories if c.get("id")}

            if not valid_ids:
                logger.error("No Coverr categories returned from API")
                return None

            raw = self._llm_pick_category_id(quote, processed_categories)
            category_id = self._normalize_llm_id(raw)

            if category_id not in valid_ids:
                retry_prompt = f"""Your previous reply was not a valid category id.

Valid ids only (copy one id exactly, nothing else):
{chr(10).join(sorted(valid_ids))}

Previous reply: {raw!r}
Quote: "{quote}"
Reply with only one valid id from the list above."""

                raw2 = self.gemini.analyze_content(retry_prompt)
                category_id = self._normalize_llm_id(raw2)

            if category_id not in valid_ids:
                logger.warning(
                    f"LLM did not return a valid Coverr category id (got {raw!r} then {raw2!r})"
                )
                return None

            logger.info(f"LLM selected Coverr category id: {category_id!r}")

            category_videos = self._get_category_videos(category_id)
            if not category_videos:
                logger.error(f"No videos found for category id: {category_id}")
                return None

            first_video = random.choice(category_videos["hits"])
            video_urls = self._extract_video_urls(first_video)

            logger.info(f"Found video URLs for category id {category_id!r}: {video_urls}")
            return video_urls

        except Exception as e:
            logger.error(f"Error in get_video_url: {str(e)}")
            return None
