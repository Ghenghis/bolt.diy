"""Authenticated short-audio transcription for DaveAI voice input."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from brain_db import log_event
from brain_db_api import require_authenticated_user


router = APIRouter(tags=["speech"])

_MAX_AUDIO_BYTES = 8 * 1024 * 1024
_ALLOWED_TYPES = {
    "audio/webm",
    "audio/wav",
    "audio/x-wav",
    "audio/ogg",
    "audio/mpeg",
    "audio/mp4",
}


def _read_env_file_value(names: tuple[str, ...]) -> str:
    for path in (
        "/etc/daveai/keys.env",
        "/opt/agent-brain/.env",
        "/opt/kilocode/.env",
        "/opt/data/.env",
    ):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                for raw in handle:
                    line = raw.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    name, value = line.split("=", 1)
                    if name.strip() in names and value.strip():
                        return value.strip().strip('"').strip("'")
        except OSError:
            continue
    return ""


def _speech_config() -> tuple[str, str]:
    key = (
        os.getenv("AZURE_SPEECH_KEY")
        or os.getenv("AZURE_TTS_KEY")
        or os.getenv("AZURE_API_KEY")
        or _read_env_file_value(
            ("AZURE_SPEECH_KEY", "AZURE_TTS_KEY", "AZURE_API_KEY", "Azure_Key")
        )
    )
    region = (
        os.getenv("AZURE_SPEECH_REGION")
        or os.getenv("AZURE_TTS_REGION")
        or os.getenv("AZURE_REGION")
        or _read_env_file_value(
            ("AZURE_SPEECH_REGION", "AZURE_TTS_REGION", "AZURE_REGION")
        )
        or "westus"
    )
    if not key:
        raise HTTPException(503, "Azure Speech key is not configured")
    return key, region


def _convert_to_pcm(source: Path, target: Path) -> None:
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(target),
            ],
            check=True,
            capture_output=True,
            timeout=20,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(422, "Audio could not be decoded") from exc


def _call_azure(audio: bytes, key: str, region: str, language: str) -> dict:
    query = urllib.parse.urlencode({"language": language, "format": "detailed"})
    endpoint = (
        f"https://{region}.stt.speech.microsoft.com/"
        f"speech/recognition/conversation/cognitiveservices/v1?{query}"
    )
    request = urllib.request.Request(
        endpoint,
        data=audio,
        method="POST",
        headers={
            "Ocp-Apim-Subscription-Key": key,
            "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000",
            "Accept": "application/json",
            "User-Agent": "DaveAI-Voice-Input",
        },
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


@router.post("/transcribe")
async def transcribe_short_audio(
    audio: UploadFile = File(...),
    language: str = "en-US",
    user: dict = Depends(require_authenticated_user),
) -> dict:
    """Convert browser audio to 16-kHz PCM and transcribe it with Azure Speech."""
    content_type = str(audio.content_type or "").split(";", 1)[0].lower()
    if content_type not in _ALLOWED_TYPES:
        raise HTTPException(415, "Unsupported audio format")
    if not language.startswith("en-") or len(language) > 10:
        raise HTTPException(400, "DaveAI voice input currently supports English locales")

    payload = await audio.read(_MAX_AUDIO_BYTES + 1)
    await audio.close()
    if not payload:
        raise HTTPException(422, "Audio is empty")
    if len(payload) > _MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio exceeds the 8 MB limit")

    suffix = {
        "audio/webm": ".webm",
        "audio/ogg": ".ogg",
        "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a",
    }.get(content_type, ".wav")

    with tempfile.TemporaryDirectory(prefix="daveai-stt-") as tmp:
        source = Path(tmp) / f"voice{suffix}"
        target = Path(tmp) / "voice.wav"
        source.write_bytes(payload)
        await asyncio.to_thread(_convert_to_pcm, source, target)
        pcm_audio = target.read_bytes()

    key, region = _speech_config()
    try:
        result = await asyncio.to_thread(
            _call_azure, pcm_audio, key, region, language
        )
    except urllib.error.HTTPError as exc:
        log_event("azure_stt_error", f"status={exc.code}")
        raise HTTPException(502, f"Azure Speech returned {exc.code}") from exc
    except Exception as exc:
        log_event("azure_stt_error", type(exc).__name__)
        raise HTTPException(502, "Azure Speech transcription failed") from exc

    status = str(result.get("RecognitionStatus") or "")
    nbest = result.get("NBest") or []
    best = nbest[0] if nbest and isinstance(nbest[0], dict) else {}
    text = str(
        best.get("Display")
        or best.get("DisplayText")
        or result.get("DisplayText")
        or result.get("Text")
        or ""
    ).strip()
    if status == "Success" and text:
        log_event(
            "azure_stt_ok",
            f"user={user.get('user_id')} chars={len(text)}",
        )
        return {"text": text, "status": "success", "language": language}
    if status in {"NoMatch", "InitialSilenceTimeout", "BabbleTimeout"}:
        return {"text": "", "status": "no_match", "language": language}
    raise HTTPException(502, f"Azure Speech recognition status: {status or 'unknown'}")
