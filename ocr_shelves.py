"""Use Mistral vision model to read book spines from shelf photos.

Sends each photo in <data-dir>/fotos/ to the vision model, asking it to
identify all visible books. Results are saved to
<data-dir>/working/vision_results.json.

The API key comes from the environment (MISTRAL_API_KEY) or config.json.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

from book_common import (
    add_data_dir_arg,
    get_model,
    load_api_key,
    load_config,
    photos_dir,
    working_dir,
)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

SYSTEM_PROMPT = """You are a careful librarian. You look at a photograph of a bookshelf
and read every visible book spine. For each book you can identify, return a JSON
array with one object per book. Each object must have these fields:

- "title": the book title as printed on the spine (string)
- "author": the author name as printed on the spine (string)
- "publisher": the publisher name if visible (string or null)
- "isbn_visible": any ISBN printed on the spine (string or null)
- "series_info": series name and volume number if visible (string or null)
- "language": best guess of the language ("de", "en", etc.) (string)
- "binding": "Hardcover", "Paperback", "Taschenbuch", or null
- "confidence": "high" if title and author are clearly readable, "medium" if partially readable, "low" if uncertain
- "notes": any additional observations (e.g., "spine partially obscured", "gold lettering")

Rules:
- Only include books where you can read at least part of the title or author.
- Read left to right, top to bottom.
- Do NOT guess or invent books. Only report what you can actually see.
- If a spine is too blurry, angled, or obscured to read, skip it or mark confidence "low".
- Return ONLY the JSON array, no other text, no markdown formatting.
"""

USER_PROMPT = """This is a photograph of a bookshelf. Please read every visible book spine
and return the books you can identify as a JSON array. Read carefully — book
spines often have small text. Include every book you can make out, even partially.

Return ONLY a JSON array of book objects. No explanation, no markdown."""


def encode_image(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("utf-8")


def mime_type(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    if ext == "jpg":
        ext = "jpeg"
    return f"image/{ext}"


def process_photo(client, photo: Path, relative: str, model: str) -> dict:
    base64_image = encode_image(photo)
    data_url = f"data:{mime_type(photo)};base64,{base64_image}"

    response = client.chat.complete(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": USER_PROMPT},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        temperature=0.1,
        max_tokens=4096,
    )

    content = response.choices[0].message.content
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )

    content = content.strip()
    # Strip markdown code fences if present
    if content.startswith("```"):
        lines = content.split("\n")
        lines = [ln for ln in lines if not ln.strip().startswith("```")]
        content = "\n".join(lines).strip()

    try:
        books = json.loads(content)
        if not isinstance(books, list):
            books = []
    except json.JSONDecodeError:
        books = []
        print("  WARNING: could not parse JSON, raw response saved")

    return {
        "model": response.model,
        "photo": relative,
        "books": books,
        "raw_response": content[:5000],
        "usage": {
            "prompt_tokens": response.usage.prompt_tokens if response.usage else None,
            "completion_tokens": response.usage.completion_tokens if response.usage else None,
            "total_tokens": response.usage.total_tokens if response.usage else None,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_data_dir_arg(parser)
    args = parser.parse_args()
    data_dir = args.data_dir

    try:
        from mistralai.client import Mistral
    except ImportError:
        sys.exit("Paket 'mistralai' fehlt — installieren mit: pip install mistralai")
    client = Mistral(api_key=load_api_key(data_dir))
    model = get_model(load_config(data_dir))

    working = working_dir(data_dir)
    working.mkdir(parents=True, exist_ok=True)
    output_file = working / "vision_results.json"

    photos = sorted(
        p for p in photos_dir(data_dir).rglob("*")
        if p.suffix.lower() in IMAGE_EXTENSIONS
    )
    if not photos:
        print("Keine Fotos gefunden im fotos/-Verzeichnis")
        return 1

    results: dict[str, dict] = {}
    if output_file.exists():
        results = json.loads(output_file.read_text(encoding="utf-8"))

    for photo in photos:
        relative = photo.relative_to(data_dir).as_posix()
        print(f"Processing: {relative}")

        try:
            result = process_photo(client, photo, relative, model)
            results[relative] = result
            book_count = len(result["books"])
            print(f"  Found {book_count} book(s)")
            for i, book in enumerate(result["books"], 1):
                title = book.get("title", "?")
                author = book.get("author", "?")
                conf = book.get("confidence", "?")
                print(f"    {i}. {title} — {author} [{conf}]")
        except Exception as exc:
            print(f"  ERROR: {exc}")
            results[relative] = {"error": str(exc), "photo": relative}

    output_file.write_text(
        json.dumps(results, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nResults saved to: {output_file}")
    total_books = sum(
        len(r.get("books", [])) for r in results.values() if "books" in r
    )
    print(f"Photos processed: {len(results)} | Total books found: {total_books}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
