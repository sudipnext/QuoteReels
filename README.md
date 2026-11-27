# QuoteReels Studio

**An open-source AI reel generator and video editor for short-form video.** Turn a prompt into a narrated video for Instagram Reels, TikTok, or YouTube Shorts. Generate a first cut with real stock footage or animated whiteboard drawings, refine it in the timeline, and export an MP4.

| Stock footage | Whiteboard animation |
| --- | --- |
| ![Stock demo that cuts between three mountain hiking clips with timed captions](docs/stock-demo.webp) | ![Whiteboard demo that compares two cups and then draws steam and an arrow on cue](docs/whiteboard-demo.gif) |
| A short hiking story made with real stock clips. | A short explainer with drawings that reveal as the narrator speaks. |

*Both previews are silent excerpts from reels generated and exported in QuoteReels.*

## What you can make

- **Stock footage reels** with clips from Pexels, Pixabay, and Coverr. You can also upload your own footage and start with a blank timeline.
- **Animated whiteboard explainers** with original drawings generated for each scene. Diagrams build in stages as the narrator explains each detail, and arrows appear when they clarify a connection.
- **Narrated, captioned videos** with editable captions and a music track you can mix with the voiceover. Local Kokoro narration can supply word timings for captions and drawings.
- **Vertical, square, or landscape MP4s** with a timeline editor for splitting, trimming, reordering, cropping, resizing, and repositioning clips.

## Quick start

Clone the repository and start it with Docker Compose.

```sh
git clone https://github.com/sudipnext/QuoteReels.git
cd QuoteReels
touch .env
docker compose up --build
```

With Podman and a Compose provider, use `podman compose up --build` in the last step. The `studio-output` volume keeps your projects between runs.

Open the editor, select **Stock**, and click **Try sample**. The bundled sample works with an empty `.env`, so you can try the timeline and export before setting up any provider keys. [Open QuoteReels Studio](http://127.0.0.1:5173/)

For your first reel from a prompt, [configure a text model and your preferred footage providers](#configure-generation). Choose **Whiteboard** to generate drawings without a stock footage API.

## Make and edit a reel

1. Describe what the reel should cover. Pick **Stock** or **Whiteboard**, choose an aspect ratio, and click **Generate reel**.
2. Select a scene and scrub the timeline. Use **Split**, **Trim in**, or **Trim out** at the playhead. Drag clips to reorder them. You can also duplicate, delete, or add clips and undo changes.
3. Open **Clip** to crop, scale, move, or replace footage. **Fit inside** preserves the shot’s proportions while you move or resize it in the frame.
4. Open **Captions** to edit the text or adjust its style. Open **Audio** to add music and mix it with the narration. Set voice, length, and opening pause in **Advanced configuration** before generating.
5. Click **Save**, then **Export MP4**. Export at the original resolution or select 720p in **Advanced configuration**.

The default frame is 9:16. Exports use H.264 video and AAC audio. Projects and exports live under `output/studio/` on a native install.

## Configure generation

Add keys for the providers you use to the root `.env`. Run `docker compose up -d` again to apply the changes to your containers, or restart the API on a native install. Keep `.env` local.

```dotenv
OPENROUTER_API_KEY=
PEXELS_API_KEY=
PIXABAY_API_KEY=
COVERR_API_KEY=
```

- **Prompt planning and Whiteboard drawings** use an OpenAI-compatible Chat Completions endpoint. OpenRouter defaults to DeepSeek V4.1 Flash. Override it with `OPENROUTER_MODEL`, or set `MODEL_PROVIDER=openai` with `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `OPENAI_MODEL` for another compatible endpoint. [Default OpenRouter model](https://openrouter.ai/deepseek/deepseek-v4.1-flash)
- **Stock footage** uses the providers whose keys you supply. Add one stock key to start, or upload your own clips in the editor.
- **Without a text model**, QuoteReels uses your prompt text as narration. Whiteboard uses handwritten text callouts when drawing generation is unavailable.

## Run without containers

Use Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 22.12 or newer, and FFmpeg with `ffprobe`, `libx264`, and `libass`. On Debian or Ubuntu the `ffmpeg` and `fonts-dejavu-core` packages cover rendering.

Start the API from the repository root.

```sh
uv sync --directory backend --locked --python 3.12
uv run --directory backend --no-sync uvicorn asgi:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the editor.

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open the editor or explore the API. If `frontend/dist` exists when the API starts, FastAPI also serves that build. [Studio](http://127.0.0.1:5173/) · [API docs](http://127.0.0.1:8000/docs) · [Built studio](http://127.0.0.1:8000/studio-ui/)

## Voice options

Auto narration prefers local **Kokoro** when configured. Its English presets are Heart, Bella, and Michael. Kokoro reads across scene boundaries in one narration track and supplies predicted word timings for the edit and captions. Other available engines include local KittenTTS, local Piper, and online Edge voices.

To add Kokoro, use the CPU runtime and official model files.

```sh
uv sync --directory backend --locked --python 3.12 --group kokoro-tts
mkdir -p output/voices/kokoro/voices
kokoro_url=https://huggingface.co/hexgrad/Kokoro-82M/resolve/main
for model_file in config.json kokoro-v1_0.pth; do
  curl -fL "$kokoro_url/$model_file" -o "output/voices/kokoro/$model_file"
done
for voice in af_heart af_bella am_michael; do
  curl -fL "$kokoro_url/voices/$voice.pt" -o "output/voices/kokoro/voices/$voice.pt"
done
```

Set `KOKORO_MODEL_DIR=output/voices/kokoro` in `.env` and restart the API. See the [Kokoro model card](https://huggingface.co/hexgrad/Kokoro-82M).

To add **KittenTTS** locally, install the optional group with `uv sync --directory backend --locked --group studio-tts`. The model weights are downloaded on first use.

To use **Piper**, install it after the base dependencies and download a voice. Keep the model and its JSON configuration together.

```sh
uv sync --directory backend --locked --python 3.12 --group piper-tts
backend/.venv/bin/python -m piper.download_voices --data-dir output/voices en_US-ljspeech-medium
```

Set `PIPER_MODEL_PATH=output/voices/en_US-ljspeech-medium.onnx` in the root `.env` and restart the API. See the [Piper voice documentation](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md).

## Contribute

Have a bug report or an idea for the editor? Share the steps to reproduce it or tell us what you were trying to make. [Open a GitHub issue](https://github.com/sudipnext/QuoteReels/issues/new)

## License and credits

QuoteReels is distributed under the [MIT License](LICENSE).

The Stock sample uses a Lago di Braies photograph with a crop and slow push-in. [Luca Bravo on Unsplash](https://unsplash.com/photos/ESkw2ayO2As)

The Stock demo uses three clips from Pexels. [Sergio Raffa](https://www.pexels.com/video/hiker-exploring-mountain-trail-with-dog-34700249/) · [Ravi Kant](https://www.pexels.com/video/a-person-standing-on-top-of-a-mountain-with-their-arms-outstretched-28185282/) · [Ahmed](https://www.pexels.com/video/hiker-exploring-misty-mountain-trail-31640241/)

The generation screens use the Sprinting and Levitate animations. [Pablo Stanley’s CC0 Open Doodles](https://www.opendoodles.com/about)
