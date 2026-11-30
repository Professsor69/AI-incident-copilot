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

    Each section chunk retains its parent document H1 title so the dense
    embedder and cross-encoder reranker always see which runbook a section
    belongs to.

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
        doc_title = sections[0].strip()

        for idx, section in enumerate(sections):
            clean_text = section.strip()
            if not clean_text:
                continue

            # Skip standalone H1 title block when ## sections exist (title is prepended below)
            if idx == 0 and len(sections) > 1 and clean_text.startswith("# "):
                continue

            # Re-add the ## header prefix stripped by split() and attach parent title
            if not clean_text.startswith("#"):
                section_heading = clean_text.splitlines()[0].strip()
                clean_text = f"{doc_title}\n\n## {clean_text}" if doc_title else f"## {clean_text}"
            else:
                section_heading = clean_text.splitlines()[0].strip()

            chunk_id = f"{filename}-{idx}-{section_heading[:24].strip()}"
            chunks.append(
                {
                    "id": chunk_id,
                    "text": clean_text,
                    "source": filename,
                }
            )

    return chunks
