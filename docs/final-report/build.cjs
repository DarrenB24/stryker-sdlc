// Builds StrykerIT_CodingFactory_FinalReport.docx from content.cjs and figs/. Needs the docx npm package:
// npm install --prefix /tmp/docx-build docx && NODE_PATH=/tmp/docx-build/node_modules node build.cjs
const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, ImageRun, Table, TableRow, TableCell, WidthType, ShadingType, AlignmentType,
  HeadingLevel, LevelFormat, Header, Footer, PageNumber, BorderStyle, TableLayoutType, VerticalAlign,
} = require('docx');

const BLOCKS = require('./content.cjs');
const FIGS = path.join(__dirname, 'figs');
const OUT = path.join(__dirname, 'StrykerIT_CodingFactory_FinalReport.docx');

const NAVY = '156082', INK = '1F1F1F', MUTED = '595959', LIGHT = 'DCE6F2', RULE = 'A6BDD9';
const FONT = 'Arial';
const IN = 1440;

// ---- number figures and tables in order of appearance
const num = { fig: {}, tab: {} };
let nf = 0, nt = 0;
for (const b of BLOCKS) {
  if (b[0] === 'fig') num.fig[b[1].id] = ++nf;
  if (b[0] === 'table') num.tab[b[1].id] = ++nt;
}
const refs = (t) => t.replace(/\{(fig|tab):([\w-]+)\}/g, (_, k, id) => {
  const n = num[k][id];
  if (!n) throw new Error(`unknown ref ${k}:${id}`);
  return `${k === 'fig' ? 'Figure' : 'Table'} ${n}`;
});

// **bold** -> runs
function runs(text, opts = {}) {
  const out = [];
  refs(text).split(/(\*\*[^*]+\*\*)/).forEach((part) => {
    if (!part) return;
    const bold = part.startsWith('**');
    out.push(new TextRun({ text: bold ? part.slice(2, -2) : part, bold: bold || opts.bold, color: opts.color, size: opts.size, font: FONT, italics: opts.italics }));
  });
  return out;
}

const body = (text, extra = {}) => new Paragraph({ children: runs(text), spacing: { after: 140, line: 276 }, ...extra });

function caption(text, before) {
  return new Paragraph({
    children: runs(text, { size: 18, color: MUTED }),
    spacing: before ? { before: 60, after: 80 } : { before: 80, after: 220 },
    keepNext: before,
  });
}

let listInstance = 0;
function list(items, numbered) {
  const inst = ++listInstance;
  return items.map((t) => new Paragraph({
    children: runs(t),
    numbering: { reference: numbered ? 'numbers' : 'bullets', level: 0, instance: numbered ? inst : undefined },
    spacing: { after: 90, line: 276 },
  }));
}

function cell(text, width, { header = false, align = 'left', size = 18, bold = false, shade, keep = false } = {}) {
  return new TableCell({
    width: { size: Math.round(width * IN), type: WidthType.DXA },
    shading: header ? { type: ShadingType.CLEAR, color: 'auto', fill: NAVY } : shade ? { type: ShadingType.CLEAR, color: 'auto', fill: shade } : undefined,
    margins: { top: 60, bottom: 60, left: 90, right: 90 },
    verticalAlign: VerticalAlign.TOP,
    children: [new Paragraph({
      alignment: align === 'center' ? AlignmentType.CENTER : AlignmentType.LEFT,
      children: runs(text, { bold: header || bold, color: header ? 'FFFFFF' : INK, size }),
      spacing: { after: 0, line: 252 },
      keepNext: keep,
    })],
  });
}

function table(o) {
  const size = Math.round((o.fontSize || 9.5) * 2);
  const align = o.align || o.cols.map(() => 'left');
  const border = { style: BorderStyle.SINGLE, size: 4, color: RULE };
  const short = !o.split && o.rows.length <= 12;
  const rows = [new TableRow({ tableHeader: true, cantSplit: true, children: o.head.map((h, i) => cell(h, o.cols[i], { header: true, align: align[i], size, keep: true })) })];
  o.rows.forEach((r, ri) => rows.push(new TableRow({
    cantSplit: true,
    children: r.map((c, i) => cell(c, o.cols[i], { align: align[i], size, bold: o.boldLast && ri === o.rows.length - 1, shade: ri % 2 ? 'F4F7FB' : undefined, keep: short && ri < o.rows.length - 1 })),
  })));
  const width = Math.round(o.cols.reduce((a, b) => a + b, 0) * IN);
  return [
    caption(`**Table ${num.tab[o.id]}.** ${o.caption}`, true),
    new Table({
      width: { size: width, type: WidthType.DXA },
      columnWidths: o.cols.map((c) => Math.round(c * IN)),
      layout: TableLayoutType.FIXED,
      borders: { top: border, bottom: border, left: border, right: border, insideHorizontal: border, insideVertical: border },
      rows,
    }),
    new Paragraph({ children: [], spacing: { after: 160 } }),
  ];
}

function pngSize(file) {
  const b = fs.readFileSync(file);
  return [b.readUInt32BE(16), b.readUInt32BE(20)];
}

function figure(o) {
  const file = path.join(FIGS, o.file);
  const [w, h] = pngSize(file);
  const wpx = o.w * 96, hpx = (wpx * h) / w;
  return [
    new Paragraph({
      alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 0 },
      children: [new ImageRun({ type: 'png', data: fs.readFileSync(file), transformation: { width: Math.round(wpx), height: Math.round(hpx) },
        altText: { title: `Figure ${num.fig[o.id]}`, description: o.caption, name: o.file } })],
    }),
    caption(`**Figure ${num.fig[o.id]}.** ${o.caption}`, false),
  ];
}

function boxed(text, fill, borderColor) {
  const b = { style: BorderStyle.SINGLE, size: 8, color: borderColor, space: 6 };
  return new Paragraph({
    children: runs(text),
    shading: { type: ShadingType.CLEAR, color: 'auto', fill },
    border: { top: b, bottom: b, left: b, right: b },
    spacing: { before: 120, after: 200, line: 276 },
    indent: { left: 120, right: 120 },
  });
}

// ---- title page
function titlePage() {
  const p = (text, o = {}) => new Paragraph({ children: runs(text, o), spacing: { after: o.after ?? 120 }, alignment: o.align });
  return [
    new Paragraph({ children: [], spacing: { before: 1800 } }),
    p('STRYKER IT  ·  UNIVERSITY OF MICHIGAN MAJOR DESIGN EXPERIENCE (MDP)', { size: 18, color: MUTED, bold: true, after: 240 }),
    p('Building a Coding Factory', { size: 56, color: NAVY, bold: true, after: 120 }),
    p('Final report: a URS-to-app pipeline of cooperating AI agents, measured against single-agent baselines', { size: 28, color: INK, after: 480 }),
    new Paragraph({ children: [], border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: RULE, space: 1 } }, spacing: { after: 360 } }),
    p('**Prepared by:** Darren Babosha, Luke Davey, Danny Huang, Simran Kheterpal, Angelina Lee, Rohit Menon, Lance Ying', { size: 22 }),
    p('**Sponsor:** Stryker. **Project sponsor:** Scott Austin. **Technical mentors:** Olivier Moulin, Steven Scott, Blake Tindol', { size: 22 }),
    p('**Date:** December 4, 2026  ·  **Version:** 1.0', { size: 22, after: 360 }),
    p('Internal: covered by the NDA between Stryker and the University of Michigan.', { size: 18, color: MUTED }),
  ];
}

function contents() {
  const items = BLOCKS.filter((b) => b[0] === 'h1').map((b) => b[1]);
  return [
    new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: 'Contents', font: FONT })] }),
    ...items.map((t) => new Paragraph({ children: runs(t, { size: 21 }), spacing: { after: 70 } })),
  ];
}

// ---- body
const children = [...titlePage(), new Paragraph({ pageBreakBefore: true, children: [] }), ...contents(), new Paragraph({ pageBreakBefore: true, children: [] })];
let first = true;
for (const b of BLOCKS) {
  const [kind, v] = b;
  if (kind === 'h1') {
    children.push(new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: v, font: FONT })], pageBreakBefore: false }));
    first = false;
  } else if (kind === 'h2') children.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text: v, font: FONT })] }));
  else if (kind === 'h3') children.push(new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun({ text: v, font: FONT })] }));
  else if (kind === 'p') children.push(body(v));
  else if (kind === 'bullets') children.push(...list(v, false));
  else if (kind === 'numbered') children.push(...list(v, true));
  else if (kind === 'table') children.push(...table(v));
  else if (kind === 'fig') children.push(...figure(v));
  else if (kind === 'note') children.push(boxed(v, LIGHT, RULE));
  else if (kind === 'todo') children.push(boxed(`**To add before submission.** ${v}`, 'FFF4CC', 'E5AE00'));
  else if (kind === 'pagebreak') children.push(new Paragraph({ pageBreakBefore: true, children: [] }));
}

const heading = (size, color, before, after) => ({ run: { font: FONT, size, bold: true, color }, paragraph: { spacing: { before, after }, keepNext: true, keepLines: true } });

const doc = new Document({
  creator: 'Stryker IT MDP team',
  title: 'Building a Coding Factory: Final Report',
  description: 'Final report for the Stryker coding factory project',
  styles: {
    default: { document: { run: { font: FONT, size: 22, color: INK } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, ...heading(32, NAVY, 120, 200), paragraph: { spacing: { before: 120, after: 200 }, keepNext: true, keepLines: true, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, ...heading(26, NAVY, 280, 120), paragraph: { spacing: { before: 280, after: 120 }, keepNext: true, keepLines: true, outlineLevel: 1 } },
      { id: 'Heading3', name: 'Heading 3', basedOn: 'Normal', next: 'Normal', quickFormat: true, ...heading(22, INK, 200, 80), paragraph: { spacing: { before: 200, after: 80 }, keepNext: true, keepLines: true, outlineLevel: 2 } },
    ],
  },
  numbering: {
    config: [
      { reference: 'bullets', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 240 } } } }] },
      { reference: 'numbers', levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 300 } } } }] },
    ],
  },
  sections: [{
    properties: { titlePage: true, page: { size: { width: 12240, height: 15840 }, margin: { top: IN, bottom: IN, left: IN, right: IN, header: 600, footer: 600 } } },
    headers: {
      default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ text: 'Building a Coding Factory  ·  Final report', size: 16, color: MUTED, font: FONT })] })] }),
      first: new Header({ children: [new Paragraph({ children: [] })] }),
    },
    footers: {
      default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [
        new TextRun({ children: ['Page ', PageNumber.CURRENT, ' of ', PageNumber.TOTAL_PAGES], size: 16, color: MUTED, font: FONT })] })] }),
      first: new Footer({ children: [new Paragraph({ children: [] })] }),
    },
    children,
  }],
});

Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(OUT, buf); console.log('wrote', OUT, `${nf} figures, ${nt} tables`); });
