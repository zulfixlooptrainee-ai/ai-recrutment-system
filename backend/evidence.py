"""Extract short, job-related excerpts without relying on the AI worker."""
import re
from io import BytesIO

from pypdf import PdfReader


def pdf_text(content):
    try:
        reader = PdfReader(BytesIO(content))
        return '\n'.join((reader.pages[i].extract_text() or '')[:10000]
                         for i in range(min(len(reader.pages), 12)))[:50000]
    except Exception:
        return ''


def excerpts(text, criteria):
    lines = [' '.join(line.split()) for line in text.splitlines() if line.strip()]
    lines = [s for s in lines if not re.search(r'@|\b(?:phone|address|gender|religion|nationality|marital|birth)\b', s, re.I)]
    highlights = []
    for i, line in enumerate(lines):
        if re.search(r'\b(?:stack|built|developed|implemented|designed|reduced|improved|created|tested|deployed|achieved|certified|certifications?|projects?|tools|architecture|experience|education|technologies|languages|databases)\b|^\d+\s*/', line, re.I):
            highlights.append(' '.join(lines[i:i+2])[:400])
    matches = {}
    for criterion in criteria:
        value = re.split(r'[:\t]', criterion, maxsplit=1)[-1]
        terms = re.split(r'[,;]|\s+(?:and|or)\s+', value, flags=re.I)
        for term in terms:
            term = term.strip()
            if not term or term.lower() in ('equivalent', 'preferred', 'required'):
                continue
            pattern = r'(?<!\w)' + re.escape(term) + r'(?!\w)'
            if re.fullmatch(r'\d+ years?', term, re.I):
                pattern = r'\b\d+(?:\.\d+)?\+?\s+years?\b'
                term = 'Experience duration (verify dates)'
            for i, line in enumerate(lines):
                found = re.search(pattern, line, re.I)
                if found:
                    start = max(0, found.start()-100)
                    matches[term] = ' '.join(lines[i:i+2])[start:start+350]
                    break
    return {'readable': bool(text.strip()), 'matches': matches, 'highlights': highlights[:10]}
