// AST Combined web patcher: builds an image from the four Official version ROMs with a BPS
// patch made by tools/make_release.py web. Everything runs in the browser; nothing is uploaded.
//
// The patch's source is the four ROMs one after the other (weeks 1-4, each with its 512-byte
// copier header, as the site's zips hold them). manifest.json lists the ROMs (size and CRC32)
// and the images (patch file, size, CRC32).

const HEADER = new Uint8Array(512); HEADER[0] = 0x80;     // the Official ROMs' copier header

const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

export function crc32(data, crc = 0) {
  crc = ~crc >>> 0;
  for (let i = 0; i < data.length; i++) crc = CRC_TABLE[(crc ^ data[i]) & 0xFF] ^ (crc >>> 8);
  return ~crc >>> 0;
}

async function inflateRaw(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

// The files in a zip whose names end in .smc or .sfc: [{name, data}]
async function unzipRoms(buf) {
  const u8 = new Uint8Array(buf), dv = new DataView(buf);
  let eocd = -1;
  for (let i = u8.length - 22; i >= Math.max(0, u8.length - 22 - 65535); i--) {
    if (dv.getUint32(i, true) === 0x06054B50) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error('not a zip file');
  const count = dv.getUint16(eocd + 10, true);
  let p = dv.getUint32(eocd + 16, true);
  const out = [];
  for (let k = 0; k < count; k++) {
    if (dv.getUint32(p, true) !== 0x02014B50) throw new Error('damaged zip file');
    const method = dv.getUint16(p + 10, true), csize = dv.getUint32(p + 20, true);
    const nlen = dv.getUint16(p + 28, true), elen = dv.getUint16(p + 30, true), clen = dv.getUint16(p + 32, true);
    const local = dv.getUint32(p + 42, true);
    const name = new TextDecoder().decode(u8.subarray(p + 46, p + 46 + nlen));
    p += 46 + nlen + elen + clen;
    if (!/\.(smc|sfc)$/i.test(name)) continue;
    const start = local + 30 + dv.getUint16(local + 26, true) + dv.getUint16(local + 28, true);
    const raw = u8.subarray(start, start + csize);
    if (method === 0) out.push({ name, data: raw.slice() });
    else if (method === 8) out.push({ name, data: await inflateRaw(raw) });
    else throw new Error(`${name}: unsupported compression in the zip`);
  }
  return out;
}

// Which week a ROM is (by size and CRC32; a ROM without its header is accepted), or null.
function identify(manifest, data) {
  for (const r of manifest.roms) {
    if (data.length === r.size && crc32(data) === r.crc32) return { week: r.week, data };
    if (data.length === r.size - 512) {
      const full = new Uint8Array(r.size); full.set(HEADER); full.set(data, 512);
      if (crc32(full) === r.crc32) return { week: r.week, data: full };
    }
  }
  return null;
}

// Read the files the player chose (zips or ROMs, any order). Returns {weeks: {1: bytes, ...},
// notes: [text]}: the notes say what was found and what wasn't usable.
export async function readFiles(manifest, files, weeks = {}) {
  const notes = [];
  for (const f of files) {
    let roms;
    try {
      const buf = await f.arrayBuffer();
      roms = /\.zip$/i.test(f.name) ? await unzipRoms(buf) : [{ name: f.name, data: new Uint8Array(buf) }];
    } catch (e) {
      notes.push(`${f.name}: ${e.message}`);
      continue;
    }
    if (!roms.length) notes.push(`${f.name}: no ROM inside`);
    for (const r of roms) {
      const id = identify(manifest, r.data);
      if (id) {
        weeks[id.week] = id.data;
        notes.push(`${r.name}: week ${id.week}`);
      } else {
        notes.push(`${r.name}: not one of the four Official version ROMs (a different version, or a patched copy)`);
      }
    }
  }
  return { weeks, notes };
}

// Apply a BPS patch. source: Uint8Array; patch: Uint8Array. Throws if a CRC32 doesn't match.
export function applyBps(source, patch) {
  const dv = new DataView(patch.buffer, patch.byteOffset, patch.byteLength);
  const text = String.fromCharCode(...patch.subarray(0, 4));
  if (text !== 'BPS1') throw new Error('not a BPS patch');
  const end = patch.length - 12;
  if (crc32(patch.subarray(0, patch.length - 4)) !== dv.getUint32(patch.length - 4, true)) throw new Error('the patch file is damaged');
  let pos = 4;
  const num = () => {
    let data = 0, shift = 1;
    for (;;) {
      const x = patch[pos++];
      data += (x & 0x7F) * shift;
      if (x & 0x80) return data;
      shift *= 128;
      data += shift;
    }
  };
  const ssize = num(), tsize = num(), msize = num();
  pos += msize;
  if (source.length !== ssize || crc32(source) !== dv.getUint32(end, true)) throw new Error('the ROMs are not the ones the patch is for');
  const out = new Uint8Array(tsize);
  let o = 0, srel = 0, trel = 0;
  while (pos < end) {
    const d = num(), cmd = d % 4, len = Math.floor(d / 4) + 1;
    if (cmd === 0) {
      out.set(source.subarray(o, o + len), o);
    } else if (cmd === 1) {
      out.set(patch.subarray(pos, pos + len), o); pos += len;
    } else if (cmd === 2) {
      const v = num(); srel += v & 1 ? -Math.floor(v / 2) : Math.floor(v / 2);
      out.set(source.subarray(srel, srel + len), o); srel += len;
    } else {
      const v = num(); trel += v & 1 ? -Math.floor(v / 2) : Math.floor(v / 2);
      for (let k = 0; k < len; k++) out[o + k] = out[trel + k];
      trel += len;
    }
    o += len;
  }
  if (crc32(out) !== dv.getUint32(end + 4, true)) throw new Error('the result is wrong (please report this)');
  return out;
}

// Build one image (an entry of manifest.images) from the four weeks' ROMs.
export async function buildImage(manifest, weeks, image, base = '.') {
  const parts = manifest.roms.map(r => weeks[r.week]);
  const source = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { source.set(p, at); at += p.length; }
  const res = await fetch(`${base}/${image.patch}`);
  if (!res.ok) throw new Error(`couldn't download ${image.patch} (${res.status})`);
  return applyBps(source, new Uint8Array(await res.arrayBuffer()));
}

// ---- MSU-1 files (as tools/msu_pack.py names them) ----

const PCM = /^bszelda_ast([1-4])-(\d+)\.pcm$/i, VIDEO = /^bszelda_ast([1-4])\.msu$/i;

// Conn's files (File objects, as he names them) for an MSU-1 image named base (without .sfc).
// kind 'dub': week N's track t becomes base-{N*10+t}.pcm; base.msu is 'ASTV', each week's offset
// (uint32, weeks 1-4, 0 for a week not given), then the weeks' videos. kind 'spc': one week's
// tracks (week 4's if given) keep their numbers; base.msu is empty.
// Returns {renames: [{file, name}], msu: Blob, tracks: {week: count}, videos: [week], unused: [name]}.
export function msuFiles(kind, base, files) {
  const pcm = {}, video = {}, unused = [];
  for (const f of files) {
    let m;
    if ((m = PCM.exec(f.name))) (pcm[+m[1]] ||= {})[+m[2]] = f;
    else if (kind === 'dub' && (m = VIDEO.exec(f.name))) video[+m[1]] = f;
    else unused.push(f.name);
  }
  const weeks = Object.keys(pcm).map(Number).sort();
  const renames = [], tracks = {};
  if (kind === 'spc') {
    const w = weeks.includes(4) ? 4 : weeks[0];
    for (const v of weeks) if (v !== w) unused.push(...Object.values(pcm[v]).map(f => f.name));
    if (w) {
      for (const [t, f] of Object.entries(pcm[w]).sort((a, b) => a[0] - b[0])) renames.push({ file: f, name: `${base}-${t}.pcm` });
      tracks[w] = renames.length;
    }
    return { renames, msu: new Blob([]), tracks, videos: [], unused };
  }
  for (const w of weeks) {
    const list = Object.entries(pcm[w]).sort((a, b) => a[0] - b[0]);
    for (const [t, f] of list) renames.push({ file: f, name: `${base}-${w * 10 + +t}.pcm` });
    tracks[w] = list.length;
  }
  const header = new DataView(new ArrayBuffer(20));
  [0x41, 0x53, 0x54, 0x56].forEach((c, i) => header.setUint8(i, c));      // 'ASTV'
  let at = 20;
  const parts = [header.buffer];
  for (const w of [1, 2, 3, 4]) {
    if (!video[w]) continue;
    header.setUint32(4 * w, at, true);
    at += video[w].size;
    parts.push(video[w]);
  }
  return { renames, msu: new Blob(parts), tracks, videos: Object.keys(video).map(Number).sort(), unused };
}

function download(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = el('a', { href: url, download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 600000);
}

// ---- the page ----

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v);
  }
  for (const k of kids) e.append(k);
  return e;
}

async function page() {
  const app = document.getElementById('app');
  if (!app) return;
  if (typeof DecompressionStream === 'undefined') {
    app.textContent = 'This browser is too old for the patcher (it lacks DecompressionStream). Please use a current Firefox, Chrome, Edge or Safari.';
    return;
  }
  const manifest = await (await fetch('manifest.json')).json();
  document.getElementById('version').textContent = manifest.version;
  const state = { weeks: {} };
  const weekList = el('ul', { class: 'weeks' });
  const notes = el('ul', { class: 'notes' });
  const status = el('p', { class: 'status' });
  const input = el('input', { type: 'file', multiple: '', accept: '.zip,.smc,.sfc', id: 'files' });
  const drop = el('label', { class: 'drop', for: 'files' }, 'Drop ast1.zip to ast4.zip here, or click to choose them', input);
  const images = el('div', { class: 'images' });
  manifest.images.forEach((im, k) => {
    images.append(el('label', {}, el('input', Object.assign({ type: 'radio', name: 'image', value: k }, k === 0 ? { checked: '' } : {})),
      ' ', el('b', {}, im.label), el('br'), el('small', {}, `${im.file}${im.note ? ' - ' + im.note : ''}`)));
  });
  const button = el('button', { disabled: '' }, 'Build and download');

  const refresh = () => {
    weekList.replaceChildren(...manifest.roms.map(r => el('li', { class: state.weeks[r.week] ? 'ok' : 'missing' },
      `Week ${r.week}: ${state.weeks[r.week] ? 'found' : 'missing'}`)));
    const ready = manifest.roms.every(r => state.weeks[r.week]);
    if (ready) button.removeAttribute('disabled'); else button.setAttribute('disabled', '');
  };
  const add = async files => {
    status.textContent = 'Reading...';
    const r = await readFiles(manifest, files, state.weeks);
    notes.replaceChildren(...r.notes.map(n => el('li', {}, n)));
    status.textContent = '';
    refresh();
  };
  input.addEventListener('change', () => add([...input.files]));
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('over'); add([...e.dataTransfer.files]); });
  button.addEventListener('click', async () => {
    const im = manifest.images[+document.querySelector('input[name=image]:checked').value];
    button.setAttribute('disabled', '');
    status.textContent = `Building ${im.file}...`;
    try {
      const out = await buildImage(manifest, state.weeks, im);
      download(new Blob([out], { type: 'application/octet-stream' }), im.file);
      status.textContent = `Done: ${im.file} (check your downloads).` + (im.msu ? ' This image needs Conn\'s MSU-1 files: see step 4.' : '');
    } catch (e) {
      status.textContent = `Failed: ${e.message}`;
    }
    refresh();
  });
  refresh();

  // 4. MSU-1 files: shown when an MSU-1 image is chosen. Only the file names are read (and, for
  // the dub, the four videos are joined into one download), so the audio is never loaded.
  const msuInput = el('input', { type: 'file', multiple: '', id: 'msufiles' });   // no accept: phones may grey out .pcm
  const msuDrop = el('label', { class: 'drop', for: 'msufiles' }, '', msuInput);
  const msuIntro = el('p'), msuOut = el('div', { class: 'msu' });
  const msuStep = el('div', {}, el('h2', {}, '4. MSU-1 files'), msuIntro, msuDrop, msuOut);
  let msuChosen = [];
  const msuRefresh = () => {
    const im = manifest.images[+images.querySelector('input[name=image]:checked').value];
    msuStep.hidden = !im.msu;
    if (!im.msu) return;
    const kind = im.msu === 'spc' ? 'spc' : 'dub', base = im.file.replace(/\.sfc$/i, '');
    msuIntro.textContent = kind === 'dub'
      ? `${im.file} needs Conn's English dub files, as downloaded: the tracks bszelda_ast1-1.pcm to bszelda_ast4-5.pcm and the videos bszelda_ast1.msu to bszelda_ast4.msu. Choose them here (you can do this without building again). The page joins the four videos into ${base}.msu and lists the new name of each track. Nothing is uploaded, and the tracks aren't read.`
      : `${im.file} needs Conn's SPC replacement tracks, as downloaded (bszelda_ast4-1.pcm and so on; one week's set serves all four weeks). Choose them here (you can do this without building again). The page lists the new name of each track and makes the empty ${base}.msu that some emulators look for. Nothing is uploaded.`;
    msuDrop.firstChild.textContent = kind === 'dub' ? 'Drop the .pcm and .msu files here, or click to choose them' : 'Drop the .pcm files here, or click to choose them';
    if (!msuChosen.length) { msuOut.replaceChildren(); return; }
    const r = msuFiles(kind, base, msuChosen);
    const kids = [];
    const found = [1, 2, 3, 4].map(w => `Week ${w}: ${r.tracks[w] || 0} track${r.tracks[w] === 1 ? '' : 's'}` + (kind === 'dub' ? `, video ${r.videos.includes(w) ? 'found' : 'missing'}` : ''));
    kids.push(el('ul', { class: 'notes' }, ...found.filter((_, k) => kind === 'dub' || r.tracks[k + 1]).map(t => el('li', {}, t))));
    if (r.unused.length) kids.push(el('p', { class: 'notes' }, 'Not used: ' + r.unused.join(', ')
      + (kind === 'dub' && r.unused.some(n => /ast4-5a\.pcm$/i.test(n)) ? ' (to use the other bad ending, rename bszelda_ast4-5a.pcm to bszelda_ast4-5.pcm first, as Conn\'s readme says)' : '')));
    if (kind === 'dub' && r.videos.length < 4) kids.push(el('p', { class: 'notes' }, `The video of week ${[1, 2, 3, 4].filter(w => !r.videos.includes(w)).join(', ')} is missing: choose all four videos, or that week's intro won't play properly.`));
    const save = el('button', {}, `Download ${base}.msu`);
    save.addEventListener('click', () => download(r.msu, `${base}.msu`));
    kids.push(el('p', {}, save, kind === 'dub' ? ` (${(r.msu.size / 1048576).toFixed(1)} MB)` : ''));
    if (r.renames.length) {
      kids.push(el('p', {}, `Then rename the tracks in your file manager as below, and put them, ${base}.msu and ${im.file} in one folder. (If you renamed the image, use its new name in place of ${base}.) Or save a renamed copy of each with its link, if your phone has room for a second copy.`));
      kids.push(el('table', {}, el('tr', {}, el('th', {}, 'Conn\'s file'), el('th', {}, 'New name')),
        ...r.renames.map(({ file, name }) => {
          const a = el('a', { href: '#' }, name);
          a.addEventListener('click', e => { e.preventDefault(); download(file, name); });
          return el('tr', {}, el('td', {}, file.name), el('td', {}, a));
        })));
    }
    msuOut.replaceChildren(...kids);
  };
  const msuAdd = files => { msuChosen = [...msuChosen.filter(f => !files.some(g => g.name === f.name)), ...files]; msuRefresh(); };
  msuInput.addEventListener('change', () => msuAdd([...msuInput.files]));
  msuDrop.addEventListener('dragover', e => { e.preventDefault(); msuDrop.classList.add('over'); });
  msuDrop.addEventListener('dragleave', () => msuDrop.classList.remove('over'));
  msuDrop.addEventListener('drop', e => { e.preventDefault(); msuDrop.classList.remove('over'); msuAdd([...e.dataTransfer.files]); });
  images.addEventListener('change', msuRefresh);
  msuRefresh();

  app.replaceChildren(
    el('h2', {}, '1. The four ROMs'), drop, weekList, notes,
    el('h2', {}, '2. The image'), images,
    el('h2', {}, '3. Build'), button, status, msuStep);
}

page();
