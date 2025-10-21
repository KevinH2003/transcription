import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import difflib
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List
import urllib.parse

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from redlines import Redlines
from tqdm import tqdm

# -------- OpenAI (lazy import so unit tests don't require it) --------
def load_openai_client(api_key_path: Path):
    api_key = api_key_path.read_text(encoding="utf-8").strip()
    os.environ["OPENAI_API_KEY"] = api_key
    try:
        from openai import OpenAI
    except Exception as e:
        print("Please 'pip install openai' first.", file=sys.stderr)
        raise
    return OpenAI()


@dataclass
class Rationale:
    summary: str
    examples: List[str]


@dataclass
class ChunkResult:
    edited_text: str
    rationales: List[Rationale]


def docx_to_markdown(docx_path: Path) -> str:
    """Extract paragraphs from DOCX and return a simple Markdown string."""
    doc = Document(str(docx_path))
    lines = []
    for p in doc.paragraphs:
        text = p.text.rstrip()
        if not text:
            lines.append("")
            continue
        # Basic heading heuristic
        if re.match(r"^\s*(Chapter|CHAPTER)\b", text):
            lines.append(f"# {text}")
        else:
            lines.append(text)
    # Collapse excessive blank lines
    md = "\n".join(lines)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip() + "\n"

def chunk_text(s: str, max_chars: int = 5000) -> List[str]:
    """Greedy chunk by paragraphs up to ~max_chars.
       Paragraphs are split by ANY newline."""
    # split on single newlines instead of requiring double \n\n
    paras = [p.strip() for p in s.split("\n") if p.strip()]
    chunks, cur, cur_len = [], [], 0
    
    for para in paras:
        add_len = len(para) + 1  # +1 for newline when joined
        if cur_len + add_len > max_chars and cur:
            # flush current chunk
            chunks.append("\n".join(cur))
            cur, cur_len = [para], len(para)
        else:
            cur.append(para)
            cur_len += add_len

    if cur:
        chunks.append("\n".join(cur))

    return chunks

def call_model(client, model: str, system_prompt: str, user_chunk: str, temperature: float = 0.2) -> ChunkResult:
    """Ask the model to line-edit the chunk and return JSON with edited_text and rationales."""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Please edit this chapter. DO NOT MESS WITH THE LINE BREAKS.\n ORIGINAL CHUNK:\n{user_chunk}"},
    ]
    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temperature,
        response_format={"type": "json_object"},
    )
    data = json.loads(resp.choices[0].message.content)
    rats = [Rationale(summary=r.get("summary","").strip(), examples=[str(x) for x in (r.get("examples") or [])]) for r in data.get("rationales", [])]
    return ChunkResult(edited_text=data.get("edited_text","").rstrip()+"\n", rationales=rats)


def write_text(path: Path, s: str):
    path.write_text(s, encoding="utf-8")


def ensure_pandoc_or_die():
    if shutil.which("pandoc") is None:
        print("ERROR: Pandoc not found on PATH. Install from https://pandoc.org/install.html", file=sys.stderr)
        sys.exit(2)

def convert_critic_to_docx(critic_md_path: Path, out_docx: Path):
    """
    Convert a Markdown file containing CriticMarkup ({++ ++}, {-- --}, {~~ ~> ~~}, {>> <<})
    into a DOCX with real Word tracked changes.

    Requires:
      - pandoc on PATH
      - Lua filters:
          * critic-to-trackchanges.lua  (turns insertions/deletions into DOCX revisions) 

    Search order for filters:
      1) current working directory
      2) directory of this script (__file__)

    Raises RuntimeError with stderr if conversion fails.
    """
    critic_md_path = Path(critic_md_path).resolve()
    out_docx = Path(out_docx).resolve()

    if not critic_md_path.exists():
        raise FileNotFoundError(f"CriticMarkup source not found: {critic_md_path}")

    pandoc = shutil.which("pandoc")
    if not pandoc:
        raise RuntimeError("pandoc not found on PATH. Install it (e.g., conda-forge pandoc) and try again.")

    # Locate Lua filters
    cwd = Path.cwd()
    here = Path(__file__).parent if "__file__" in globals() else cwd

    def find_filter(name: str):
        for base in (cwd, here):
            p1 = base / name
            if p1.exists():
                return str(p1)
        return None

    track_filter  = find_filter("critic-to-trackchanges.lua")

    if not track_filter:
        raise RuntimeError(
            "critic-to-trackchanges.lua not found. Download it and place it "
            "next to this script or run directory."
        )

    # Build pandoc command
    cmd = [pandoc,
           str(critic_md_path),
           "-f", "markdown",
           "-t", "docx",
           "--lua-filter", track_filter]

    # Ensure output directory exists
    out_docx.parent.mkdir(parents=True, exist_ok=True)
    cmd.extend(["-o", str(out_docx)])

    try:
        proc = subprocess.run(cmd, check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        stdout = e.stdout.decode(errors="ignore") if e.stdout else ""
        stderr = e.stderr.decode(errors="ignore") if e.stderr else ""
        raise RuntimeError(
            "Pandoc conversion failed.\n\n"
            f"Command: {' '.join(cmd)}\n\nSTDOUT:\n{stdout}\n\nSTDERR:\n{stderr}"
        )


def find_changed_paragraph_indices(original_md: str, edited_md: str) -> List[int]:
    """Heuristic: mark paragraph indices that differ after splitting on blank lines."""
    o_paras = [p.strip() for p in original_md.split("\n\n")]
    e_paras = [p.strip() for p in edited_md.split("\n\n")]
    n = min(len(o_paras), len(e_paras))
    changed = []
    for i in range(n):
        if o_paras[i] != e_paras[i]:
            changed.append(i)
    if len(e_paras) != len(o_paras):
        changed.extend(range(n, max(len(o_paras), len(e_paras))))
    return sorted(set(changed))

def _tokenize_words(text: str):
    # Split into tokens while keeping punctuation/whitespace separate
    # e.g., "old, beaten-up" -> ["old", ",", " ", "beaten", "-", "up"]
    return re.findall(r"\w+|[^\w\s]|\s+", text, flags=re.UNICODE)

def criticmarkup_diff_text(a: str, b: str) -> str:
    """
    Produce CriticMarkup by diffing word tokens.
    Replacements become {--old--}{++new++}; pure inserts {++..++}; pure deletes {--..--}.
    """
    a_toks = _tokenize_words(a)
    b_toks = _tokenize_words(b)
    sm = difflib.SequenceMatcher(a=a_toks, b=b_toks)
    out = []
    for tag, ai, aj, bi, bj in sm.get_opcodes():
        if tag == "equal":
            out.extend(a_toks[ai:aj])
        elif tag == "replace":
            old = "".join(a_toks[ai:aj])
            new = "".join(b_toks[bi:bj])
            if old:
                out.append("{--" + old + "--}")
            if new:
                out.append("{++" + new + "++}")
        elif tag == "delete":
            old = "".join(a_toks[ai:aj])
            if old:
                out.append("{--" + old + "--}")
        elif tag == "insert":
            new = "".join(b_toks[bi:bj])
            if new:
                out.append("{++" + new + "++}")
    return "".join(out)

def criticmarkup_diff_blocks(original_md: str, edited_md: str) -> str:
    """
    Diff paragraph-by-paragraph (split on blank lines) and emit CriticMarkup Markdown.
    Keeps structure stable and avoids run-on markup across paragraphs.
    """
    a_paras = original_md.split("\n\n")
    b_paras = edited_md.split("\n\n")
    # Align paragraphs by index (simple, works well if chunk editing preserves structure)
    n = max(len(a_paras), len(b_paras))
    out_paras = []
    for i in range(n):
        a = a_paras[i] if i < len(a_paras) else ""
        b = b_paras[i] if i < len(b_paras) else ""
        if a == b:
            out_paras.append(a)
        else:
            out_paras.append(criticmarkup_diff_text(a, b))
    return "\n\n".join(out_paras) + "\n"


# ---------------- DOCX comments helpers (best-effort, paragraph-level) ----------------

def _get_or_add_comments_part(document_part):
    # Try to access or create comments part
    part = document_part
    if getattr(part, "comments_part", None) is None:
        # Create an empty comments part
        comments = OxmlElement("w:comments")
        comments.set(qn("xmlns:w"), "http://schemas.openxmlformats.org/wordprocessingml/2006/main")
        rel = part.relate_to(
            part.partname.replace(".xml", "") + "/comments.xml",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
        )
        # Attach the element to the related part
        rel.target_part._element = comments
        part._comments_part = rel.target_part
    return part.comments_part


def add_comment_to_paragraph(paragraph: Paragraph, comment_text: str, author: str = "AI Editor"):
    """Attach a simple comment to a paragraph by adding comment range markers and a reference."""
    doc_part = paragraph._parent.part.document_part
    comments_part = _get_or_add_comments_part(doc_part)
    comments_el = comments_part._element

    # Determine new comment id
    existing = comments_el.findall(qn("w:comment"))
    cmt_id = str(len(existing) + 1)

    # Build the w:comment
    w_comment = OxmlElement("w:comment")
    w_comment.set(qn("w:id"), cmt_id)
    w_comment.set(qn("w:author"), author)
    p = OxmlElement("w:p")
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = comment_text
    r.append(t); p.append(r); w_comment.append(p)
    comments_el.append(w_comment)

    # Insert range start/end and reference
    p_el = paragraph._p
    start = OxmlElement("w:commentRangeStart"); start.set(qn("w:id"), cmt_id)
    end = OxmlElement("w:commentRangeEnd"); end.set(qn("w:id"), cmt_id)
    ref_run = OxmlElement("w:r")
    ref = OxmlElement("w:commentReference"); ref.set(qn("w:id"), cmt_id)
    ref_run.append(ref)

    p_el.insert(0, start)
    p_el.append(end)
    p_el.append(ref_run)

def main():
    ap = argparse.ArgumentParser(description="Edit a DOCX with OpenAI, produce tracked-changes DOCX and attach comments.")
    ap.add_argument("--input", required=True, help="Path to input manuscript .docx")
    ap.add_argument("--outdir", default="edited_files", help="Output directory (will be created)")
    ap.add_argument("--prompt", default="editing_prompt.txt", help="Path to editing prompt text")
    ap.add_argument("--keyfile", default="openai_key.txt", help="Path to OpenAI API key file")
    ap.add_argument("--model", default="gpt-4o-mini", help="OpenAI model name")
    ap.add_argument("--max-chars", type=int, default=3000, help="Approx max characters per chunk")
    ap.add_argument("--temperature", type=float, default=0.2, help="Sampling temperature")
    ap.add_argument("--rate-limit-sleep", type=float, default=0.0, help="Sleep between API calls (seconds)")
    ap.add_argument("--dry-run", action="store_true", help="Skip the API calls; use original text as edited")
    args = ap.parse_args()

    in_path = Path(args.input)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    system_prompt = Path(args.prompt).read_text(encoding="utf-8")
    original_md = docx_to_markdown(in_path)
    (outdir / "original.md").write_text(original_md, encoding="utf-8")

    chunks = chunk_text(original_md, max_chars=args.max_chars)

    all_edited_parts: List[str] = []
    all_rationales: List[Rationale] = []

    if not args.dry_run:
        client = load_openai_client(Path(args.keyfile))
    else:
        client = None

    print(f"Processing {len(chunks)} chunk(s)...")
    for i, chunk in enumerate(tqdm(chunks, unit="chunk")):
        if args.dry_run:
            edited = chunk
            rats = [Rationale(summary="DRY RUN (no changes)", examples=[])]
        else:
            res = call_model(client, args.model, system_prompt, chunk, temperature=args.temperature)
            edited = res.edited_text
            rats = res.rationales
            print(edited)
        all_edited_parts.append(edited)
        all_rationales.extend(rats)
        if args.rate_limit_sleep > 0:
            time.sleep(args.rate_limit_sleep)

    edited_md = "".join(all_edited_parts)
    (outdir / "edited.md").write_text(edited_md, encoding="utf-8")

    (outdir / "rationales.json").write_text(json.dumps([asdict(r) for r in all_rationales], indent=2, ensure_ascii=False), encoding="utf-8")

    # Build CriticMarkup diff and convert to DOCX with tracked changes
    if shutil.which("pandoc") is None:
        print("ERROR: Pandoc not found. Install from https://pandoc.org/install.html", file=sys.stderr)
        sys.exit(2)

    # Build CriticMarkup from original vs edited (no HTML spans)
    diff_md = criticmarkup_diff_blocks(original_md, edited_md)
    (outdir / "diff_criticmarkup.md").write_text(diff_md, encoding="utf-8")

    redline_docx = outdir / "redline.docx"

    # Convert CriticMarkup diff → DOCX with tracked changes
    convert_critic_to_docx(outdir / "diff_criticmarkup.md", redline_docx)

    # Try to attach comments that summarize rationales
    with_comments = outdir / "redline_with_comments.docx"

    print("Done.")


if __name__ == "__main__":
    main()
