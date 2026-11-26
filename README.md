# QuoteReels Studio

QuoteReels turns a prompt into an editable short video with narration and timed captions. It can assemble stock footage or draw an animated whiteboard explainer, then export an H.264/AAC MP4.

## Run locally

Use Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 22.12 or newer, and FFmpeg with `ffprobe`, `libx264`, and `libass`. On Debian or Ubuntu the `ffmpeg` and `fonts-dejavu-core` packages cover rendering.

Create a root `.env` with the providers you plan to use. Keep this file local.

```dotenv
PEXELS_API_KEY=
PIXABAY_API_KEY=
COVERR_API_KEY=
```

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

Open [the studio](http://127.0.0.1:5173/) or [the API documentation](http://127.0.0.1:8000/docs). With a built frontend present at API startup, FastAPI also serves it at [the studio UI mount](http://127.0.0.1:8000/studio-ui/).

## Make and edit a reel

1. Describe what the reel should cover. Pick **Stock** for real footage or **Whiteboard** for animated illustrations, labels, and arrows. Choose the aspect ratio, then click **Generate reel**. **Try sample** opens a ready-to-edit project.
2. Select a scene and scrub the timeline. Use **Split**, **Trim in**, or **Trim out** to cut at the playhead. Drag clips to reorder them, or use the scene arrows. The toolbar also has duplicate, delete, undo, redo, and **Add clip**. Start from an empty timeline by uploading a clip.
3. Use **Clip** to crop, scale, move, or replace footage. **Fit inside** lets you shrink a shot and place it within the frame. Drag the preview to move it and use its corner handle to resize.
4. Use **Captions** to edit a caption segment and style the reel’s captions. Use **Audio** to add a music track and mix it with narration. Change the opening pause under **Advanced configuration** before generation.
5. Click **Save** to keep your edits. Export at the original resolution or choose 720p in **Advanced configuration**. Click **Export MP4**, then **Download MP4**.

The default frame is 9:16. Square and landscape reels are also supported. Uploaded and downloaded footage keeps its aspect ratio when cropped or fitted. **Advanced configuration** holds voice, delivery, length, opening pause, and stock preferences. Whiteboard creates fresh vector drawings from each scene's narration and uses word timings to reveal them. Arrows appear when the scene calls for a connection. Whiteboard scenes render locally and share the same timeline and export tools. Projects and MP4s are stored under `output/studio/`.

## Optional providers

The prompt planner drafts a script through the OpenAI-compatible Chat Completions API. Set `OPENROUTER_API_KEY` to use [DeepSeek V4.1 Flash](https://openrouter.ai/deepseek/deepseek-v4.1-flash), the default OpenRouter model. To select another OpenRouter model, set `OPENROUTER_MODEL`. For a different compatible endpoint, set `MODEL_PROVIDER=openai` along with `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `OPENAI_MODEL`. When no model is configured, the built-in scene planner uses the prompt text for narration.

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

## Compose

From the repository root, run `docker compose up --build` or `podman compose up --build` on a system with a working Compose provider and container runtime. The Compose configuration exposes the editor on port 5173 and the API on port 8000. The `studio-output` volume keeps projects between runs.

The stock sample includes a photograph of Lago di Braies by [Luca Bravo](https://unsplash.com/photos/ESkw2ayO2As), with a crop and slow push-in. The generation screens use the Sprinting and Levitate animations from [Pablo Stanley’s CC0 Open Doodles](https://www.opendoodles.com/about). QuoteReels is distributed under the [MIT License](LICENSE).
