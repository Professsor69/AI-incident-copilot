"""
Markdown Chunker — Phase 3.1

Splits runbook .md files by ## headers instead of arbitrary character limits.
This keeps each section (Symptoms, Triage, Root Cause, Remediation) as a
complete, coherent unit — critical for retrieval quality.
"""

import os


def get_markdown_chunks(folder_path: str = "data/runbooks") -> list[dict]:
    """
    Reads all Markdown runbooks and splits them by ## headers.

    Args:
        folder_path: Directory containing .md runbook files.

    Returns:
        List of dicts with keys: id, text, source.
    """
    chunks = []

    for filename in sorted(os.listdir(folder_path)):
        if not filename.endswith(".md"):
            continue

        file_path = os.path.join(folder_path, filename)
        with open(file_path, encoding="utf-8") as f:
            text = f.read()

        # Split by markdown ## header — preserves logical section boundaries
        sections = text.split("\n## ")

        for section in sections:
            clean_text = section.strip()
            if not clean_text:
                continue

            # Re-add the header prefix if it was stripped by the split
            if not clean_text.startswith("#"):
                clean_text = "## " + clean_text

            # ID = filename + first 15 chars of section (enough to be unique)
            chunk_id = f"{filename}-{clean_text[:15].strip()}"
            chunks.append({
                "id": chunk_id,
                "text": clean_text,
                "source": filename,
            })

    return chunks
