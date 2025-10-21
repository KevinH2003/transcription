# save as comment_changed_paragraphs.py
# Requires: python-docx

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

# ---------------------------
# Helpers: traversal & detect
# ---------------------------

def _all_paragraphs(document):
    """
    Yield every paragraph in the document, including those inside tables,
    headers, and footers. Returns python-docx Paragraph objects.
    """
    # Main body
    for p in document.paragraphs:
        yield p
    # Tables in body
    for t in document.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    yield p
                for t2 in cell.tables:
                    for row2 in t2.rows:
                        for cell2 in row2.cells:
                            for p2 in cell2.paragraphs:
                                yield p2

    # Headers/Footers
    for section in document.sections:
        # header
        hdr = section.header
        if hdr:
            for p in hdr.paragraphs:
                yield p
            for t in hdr.tables:
                for row in t.rows:
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            yield p
        # footer
        ftr = section.footer
        if ftr:
            for p in ftr.paragraphs:
                yield p
            for t in ftr.tables:
                for row in t.rows:
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            yield p

def paragraph_has_revision(paragraph):
    """
    True if the paragraph contains Word tracked changes:
    insertions (w:ins), deletions (w:del), or moves (w:moveFrom/To).
    """
    p_el = paragraph._element
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    hits = p_el.xpath('.//w:ins | .//w:del | .//w:moveFrom | .//w:moveTo')
    return bool(hits)

def revision_summary(paragraph):
    """
    Build a friendly summary like: 'Inserted: ... | Deleted: ...'
    """
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    ins_texts = [t.text for t in paragraph._element.xpath('.//w:ins//w:t') if t.text]
    del_texts = [t.text for t in paragraph._element.xpath('.//w:del//w:t') if t.text]
    ins = ' '.join(ins_texts).strip()
    dele = ' '.join(del_texts).strip()
    parts = []
    if ins:
        parts.append(f"Inserted: {ins}")
    if dele:
        parts.append(f"Deleted: {dele}")
    return " | ".join(parts) if parts else "(change present, no text payload)"""

# ---------------------------------
# Helpers: comments part & insertion
# ---------------------------------

def _get_or_create_comments_part(doc_part):
    """
    Return the comments part; create it if missing and wire the relationship.
    """
    # Try recent python-docx attribute if present
    comments_part = getattr(doc_part, 'comments_part', None)
    if comments_part is not None:
        return comments_part

    # Create /word/comments.xml
    pkg = doc_part.package
    CT_COMMENTS = 'application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml'
    # If already exists, return it (defensive)
    for part in pkg.parts:
        if part.content_type == CT_COMMENTS:
            # Relate if not related
            doc_part.relate_to(part, RT.COMMENTS)
            return part

    comments_part = pkg.create_part('/word/comments.xml', CT_COMMENTS)
    root = OxmlElement('w:comments')
    root.set(qn('xmlns:w'), 'http://schemas.openxmlformats.org/wordprocessingml/2006/main')
    comments_part._element = root
    doc_part.relate_to(comments_part, RT.COMMENTS)
    # Cache for future calls in this process
    setattr(doc_part, 'comments_part', comments_part)
    return comments_part

def _next_comment_id(comments_part):
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    existing = comments_part._element.xpath('./w:comment')
    # Word wants integer ids
    return str(len(existing) + 1)

def add_comment_to_paragraph(paragraph, text, author='AI Editor'):
    """
    Attach a Word comment covering the *entire* paragraph.
    (You can adapt to mark a specific run by inserting start/end there.)
    """
    doc_part = paragraph._parent.part
    comments_part = _get_or_create_comments_part(doc_part)
    comments_el = comments_part._element

    cid = _next_comment_id(comments_part)

    # Define comment in comments.xml
    c = OxmlElement('w:comment')
    c.set(qn('w:id'), cid)
    # (Optional) author metadata can be added via w:author, w:initials, w:date
    # c.set(qn('w:author'), author)

    c_p = OxmlElement('w:p')
    c_r = OxmlElement('w:r')
    c_t = OxmlElement('w:t')
    c_t.text = text
    c_r.append(c_t)
    c_p.append(c_r)
    c.append(c_p)
    comments_el.append(c)

    # Put a comment range around the whole paragraph
    p = paragraph._element

    # Start marker at the beginning
    start = OxmlElement('w:commentRangeStart')
    start.set(qn('w:id'), cid)
    p.insert(0, start)

    # End marker at the end (just before we drop the reference)
    end = OxmlElement('w:commentRangeEnd')
    end.set(qn('w:id'), cid)
    p.append(end)

    # Visible comment reference marker
    ref_run = OxmlElement('w:r')
    ref = OxmlElement('w:commentReference')
    ref.set(qn('w:id'), cid)
    ref_run.append(ref)
    p.append(ref_run)

# -----------------------
# Main entry point / API
# -----------------------

def annotate_changed_paragraphs(input_docx, output_docx, comment_text_fn=None, default_comment="Edited paragraph"):
    """
    Open a DOCX containing tracked changes, find paragraphs that actually
    contain edits (w:ins/w:del/etc), and add a Word comment to those paragraphs.

    - comment_text_fn: optional callable(paragraph) -> string to use as comment text.
      If not provided, we use `default_comment` or a short summary of insertions/deletions.
    """
    doc = Document(input_docx)

    count = 0
    for p in _all_paragraphs(doc):
        if paragraph_has_revision(p):
            if comment_text_fn is not None:
                text = comment_text_fn(p)
            else:
                summary = revision_summary(p)
                text = f"{default_comment}: {summary}" if summary else default_comment
            add_comment_to_paragraph(p, text)
            count += 1

    doc.save(output_docx)
    return count

# -----------------------
# Example usage (optional)
# -----------------------
if __name__ == "__main__":
    # Example: comment every changed paragraph with a brief summary
    n = annotate_changed_paragraphs(
        "out/redline.docx",
        "redlined_with_comments.docx",
        comment_text_fn=lambda p: "Change detected → " + revision_summary(p)
    )
    print(f"Annotated {n} changed paragraphs.")
