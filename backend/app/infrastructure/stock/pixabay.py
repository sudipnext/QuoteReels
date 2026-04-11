import requests
from typing import Dict, Any, Optional
import logging
from app.core.config import Config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class PixabayAPIError(Exception):
    """Custom exception for Pixabay API errors"""
    pass

class PixabayAPI:
    """Client for the Pixabay Video API"""
    
    BASE_URL = "https://pixabay.com/api/videos/"
    
    def __init__(self):
        """Initialize the Pixabay API client with the API key
        
        Args:
            api_key: Your Pixabay API key
        """
        self.api_key = Config.PIXABAY_API_KEY
        self.session = requests.Session()
        
    def _make_request(
        self, 
        params: Optional[Dict] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """Make a request to the Pixabay API
        
        Args:
            params: Query parameters for the request
            **kwargs: Additional arguments to pass to requests.request
            
        Returns:
            Dict containing the API response
            
        Raises:
            PixabayAPIError: If the request fails
        """
        try:
            if params is None:
                params = {}
                
            # Always include the API key in the parameters
            params["key"] = self.api_key
            
            response = self.session.get(
                url=self.BASE_URL,
                params=params,
                **kwargs
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error(f"Pixabay API request failed: {str(e)}")
            raise PixabayAPIError(f"Failed to fetch data: {str(e)}")
    
    def search_videos(
        self, 
        query: Optional[str] = None,
        language: str = "en",
        video_type: str = "all",
        category: Optional[str] = None,
        min_width: int = 0,
        min_height: int = 0,
        editors_choice: bool = False,
        safesearch: bool = False,
        order: str = "popular",
        page: int = 1,
        per_page: int = 20
    ) -> Dict[str, Any]:
        """Search for videos on Pixabay
        
        Args:
            query: Search term (URL encoded)
            language: Language code (default: "en")
            video_type: Type of video ("all", "film", "animation")
            category: Filter by category
            min_width: Minimum video width
            min_height: Minimum video height
            editors_choice: Only return Editor's Choice videos
            safesearch: Only return videos suitable for all ages
            order: Order of results ("popular", "latest")
            page: Page number for pagination
            per_page: Number of results per page (3-200)
            
        Returns:
            Dict containing search results
        """
        params = {
            "lang": language,
            "video_type": video_type,
            "min_width": min_width,
            "min_height": min_height,
            "editors_choice": "true" if editors_choice else "false",
            "safesearch": "true" if safesearch else "false",
            "order": order,
            "page": page,
            "per_page": per_page
        }
        
        # Only add optional parameters if they are provided
        if query:
            params["q"] = query
            
        if category:
            params["category"] = category
            
        return self._make_request(params=params)
    
    def get_video_by_id(self, video_id: str) -> Dict[str, Any]:
        """Get a specific video by its ID
        
        Args:
            video_id: The ID of the video to retrieve
            
        Returns:
            Dict containing the video data
        """
        params = {"id": video_id}
        return self._make_request(params=params)

from typing import List, Dict, Optional, Any
from app.infrastructure.llm.gemini import GeminiAPI, GeminiAPIError
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


"""
This analyzer should be able to get the random quote USING THE GEMINI and then with that text it should generate a descriptive search parameter using gemini and then it should finally call the pixabay api to get the all video through the query before making a query and then it should finally call the pixabay api video api to get the video download url and then return the video url.
"""

class PixabayAnalyzer:
    def __init__(self):
        self.gemini = GeminiAPI()
        self.pixabay = PixabayAPI()
        logger.info("PixabayAPI initialized successfully for PixabayAnalyzer.") # Changed for consistency

    def _extract_video_urls(self, video_data_param: Dict) -> Optional[Dict[str, str]]:
        """Extract and validate video URLs"""
        try:
            urls_dict = video_data_param.get("urls", {}) 
            if not urls_dict: 
                logger.warning("'_extract_video_urls' received data without 'urls' key or empty 'urls' dict.")
                return None
                
            extracted_urls = {
                "high_quality": urls_dict.get("mp4_download"),
                "standard": urls_dict.get("mp4"),
                "preview": urls_dict.get("mp4_preview")
            }
            
            # Validate that at least one URL exists and is not None
            if not any(url for url in extracted_urls.values() if url is not None):
                logger.info("No valid URLs found after mapping in _extract_video_urls. All mapped URLs were None.")
                return None
                
            return extracted_urls
            
        except Exception as e:
            logger.error(f"Error extracting video URLs: {e}")
            return None

    

    def get_video_url(self, quote: str, quote_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        1. Get video Quote (Input parameter)
        2. Using the Gemini API to analyze the quote and get the most relevant search parameter for that quote to search for the video
        3. Do the video search from the pixabay API
        4. Get the video download url from the pixabay API using _extract_video_urls
        5. Return a dictionary containing the video download urls and other relevant info.
        6. If there is no video found for the quote or an error occurs, then return None.
        """
        if not self.gemini:
            logger.error("Analyzer: GeminiAPI client not available.")
            return None
        if not self.pixabay:
            logger.error("Analyzer: PixabayAPI client not available.")
            return None

        try:
            logger.info(f"Analyzer: Analyzing quote to find video: '{quote}'")
            search_context = f"{quote_type} quote: {quote}" if quote_type else quote
            search_query = self.gemini.give_nice_searchable_parameter_for_given_text(search_context, provider='pixabay')
            
            if not search_query or not search_query.strip():
                logger.warning(f"Analyzer: Gemini did not return a valid search query for quote: '{quote}'")
                return None
            
            logger.info(f"Analyzer: Generated Pixabay search query: '{search_query}' for quote: '{quote}'")

            response = self.pixabay.search_videos(
                query=search_query,
                language="en",
                video_type="film",
                per_page=5 # Changed from 3 to 5 for similarity with Pexels
            )

            if response and response.get("hits"):
                videos_found = response["hits"]
                if not videos_found:
                    logger.warning(f"Analyzer: No videos array ('hits') found in Pixabay response for query '{search_query}'.")
                    return None

                logger.info(f"Analyzer: Found {len(videos_found)} videos on Pixabay for query '{search_query}'.")
                
                # Iterate through videos to find one with processable video data
                for video_hit in videos_found:
                    video_id = video_hit.get("id")
                    pixabay_video_data = video_hit.get("videos", {}) # Main data payload for URLs

                    if not pixabay_video_data:
                        logger.debug(f"Analyzer: Video hit ID {video_id} has no 'videos' data. Skipping.")
                        continue
                    
                    # Construct the input for _extract_video_urls
                    preview_url_small = pixabay_video_data.get("small", {}).get("url")
                    preview_url_tiny = pixabay_video_data.get("tiny", {}).get("url")
                    actual_preview_url = preview_url_small if preview_url_small else preview_url_tiny

                    input_for_extraction = {
                        "urls": {
                            "mp4_download": pixabay_video_data.get("large", {}).get("url"),
                            "mp4": pixabay_video_data.get("medium", {}).get("url"),
                            "mp4_preview": actual_preview_url
                        }
                    }
                    
                    video_urls = self._extract_video_urls(input_for_extraction)
                
                    logger.info(f"Analyzer: Extracted video URLs for category '{quote_type}' from hit ID {video_id}: {video_urls}")
                    return video_urls # Return after processing the first hit with 'videos' data
                    
                # This part is reached if all video_hits lacked 'videos' data
                logger.warning(f"Analyzer: None of the {len(videos_found)} Pixabay hits had 'videos' data for query '{search_query}'.")
                return None
            else:
                logger.warning(f"Analyzer: No videos found or empty response from Pixabay for search query: '{search_query}'. Response: {response}")
                return None

        except GeminiAPIError as e:
            logger.error(f"Analyzer: Gemini API error during search query generation for quote '{quote}': {str(e)}")
            return None
        except Exception as e:
            logger.error(f"Analyzer: Unexpected error in get_video_url for quote '{quote}': {str(e)}", exc_info=True)
            return None

    def get_video_url_for_query(self, query: str) -> Optional[Dict[str, Any]]:
        """Fetch stock video URLs from Pixabay using a raw search query (no LLM)."""
        if not self.pixabay:
            return None
        q = (query or "").strip()
        if not q:
            return None
        try:
            logger.info("Pixabay stock: search_videos query=%r per_page=5", q[:200])
            response = self.pixabay.search_videos(
                query=q,
                language="en",
                video_type="film",
                per_page=5,
            )
            if not response or not response.get("hits"):
                logger.info("Pixabay stock: no hits in response for query=%r", q[:200])
                return None
            n = len(response["hits"])
            logger.info("Pixabay stock: %d hits, picking first with URLs", n)
            for video_hit in response["hits"]:
                pixabay_video_data = video_hit.get("videos", {})
                if not pixabay_video_data:
                    continue
                preview_url_small = pixabay_video_data.get("small", {}).get("url")
                preview_url_tiny = pixabay_video_data.get("tiny", {}).get("url")
                actual_preview_url = preview_url_small if preview_url_small else preview_url_tiny
                input_for_extraction = {
                    "urls": {
                        "mp4_download": pixabay_video_data.get("large", {}).get("url"),
                        "mp4": pixabay_video_data.get("medium", {}).get("url"),
                        "mp4_preview": actual_preview_url,
                    }
                }
                urls = self._extract_video_urls(input_for_extraction)
                if urls:
                    return urls
            return None
        except Exception as e:
            logger.error(f"PixabayAnalyzer: query search failed for '{q}': {e}", exc_info=True)
            return None