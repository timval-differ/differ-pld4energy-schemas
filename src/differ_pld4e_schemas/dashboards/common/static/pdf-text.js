// @ts-check
/*
 * Text in a PDF of pdf.js: the standard Helvetica fonts (which every PDF reader
 * has, so nothing is embedded), their character widths, and text encoded and
 * wrapped for them. Characters outside the Windows Latin-1 character set are
 * printed as "?".
 */

/* Character widths of Helvetica and Helvetica-Bold (per 1000 units), ' ' to '~'. */
const PDF_WIDTHS = {
  regular: [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
  ],
  bold: [
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
    975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
    333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
  ],
};

/* Characters of the Windows Latin-1 encoding outside ISO Latin-1. */
const PDF_WIN_ANSI = {
  '€': 0x80, '‚': 0x82, '„': 0x84, '…': 0x85, '‘': 0x91, '’': 0x92, '“': 0x93,
  '”': 0x94, '•': 0x95, '–': 0x96, '—': 0x97, '™': 0x99,
};

const PDF_SUBSCRIPTS = '₀₁₂₃₄₅₆₇₈₉';

/* Text in the font's encoding: one character code per character. */
export function pdfEncode(text) {
  return [...String(text)].map((c) => {
    const subscript = PDF_SUBSCRIPTS.indexOf(c);
    if (subscript >= 0) return String(subscript);
    const code = c.codePointAt(0);
    if (code >= 32 && code <= 126) return c;
    if (code >= 0xa0 && code <= 0xff) return c;
    if (PDF_WIN_ANSI[c]) return String.fromCharCode(PDF_WIN_ANSI[c]);
    return '?';
  }).join('');
}

export function pdfTextWidth(text, font, size) {
  let width = 0;
  for (const c of text) {
    const code = c.charCodeAt(0);
    width += code >= 32 && code <= 126 ? PDF_WIDTHS[font][code - 32] : 556;
  }
  return (width * size) / 1000;
}

/* An encoded text as a PDF string; everything outside ASCII as octal escapes. */
export function pdfString(text) {
  let out = '(';
  for (const c of text) {
    const code = c.charCodeAt(0);
    if (c === '\\' || c === '(' || c === ')') out += '\\' + c;
    else if (code < 32 || code > 126) out += '\\' + code.toString(8).padStart(3, '0');
    else out += c;
  }
  return out + ')';
}

/* Encoded text broken into lines that fit the width. */
export function pdfWrap(text, font, size, width) {
  const lines = [];
  // Split before encoding: pdfEncode turns line breaks into '?'.
  for (const paragraph of String(text).split(/\r\n|\r|\n/).map(pdfEncode)) {
    let line = '';
    for (const word of paragraph.split(' ')) {
      const candidate = line ? `${line} ${word}` : word;
      if (pdfTextWidth(candidate, font, size) <= width) {
        line = candidate;
        continue;
      }
      if (line) lines.push(line);
      line = word;
      // A word longer than the line (a file name, an ID) is cut where it must be.
      while (pdfTextWidth(line, font, size) > width) {
        let cut = line.length - 1;
        while (cut > 1 && pdfTextWidth(line.slice(0, cut), font, size) > width) cut -= 1;
        lines.push(line.slice(0, cut));
        line = line.slice(cut);
      }
    }
    lines.push(line);
  }
  return lines;
}
