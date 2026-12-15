import { createHash } from 'node:crypto';
import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { homedir } from 'node:os';
import { setTimeout as delay } from 'node:timers/promises';

export const JLPT = 'https://kai-jlpt-readings.kai987.workers.dev/';
export const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const root = readFileSync(new URL('./jlpt-root.json', import.meta.url));
if (digest(root) !== '23ac1547a00ff293df719c32f56947ea118a3d0729c5d7afe0ef1596e15fe4cb')
  throw Error('Unrecognized JLPT release');
const roots = JSON.parse(root);
const prefix = 'https://raw.githubusercontent.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/90b057cd348c625b73889efc2e83f63cbb3a3872/web/public/morioki/v1/';
const local = join(homedir(), 'Documents/ChatGPT/Comprehensive-Japanese-JLPT-Vocabulary-Database/web/public/morioki/v1');
const cache = new Map();
export async function download(url, limit) {
  for (let attempt = 1; ; attempt++) {
    try {
      const res = await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(20000) });
      if (res.status !== 200) {
        await res.body?.cancel();
        throw Object.assign(Error('Recording source unavailable: ' + res.status), {permanent: res.status < 500 && ![408,429].includes(res.status)});
      }
      const bytes = Buffer.from(await res.arrayBuffer());
      if (!bytes.length || bytes.length > limit) throw Object.assign(Error('Invalid size'), {permanent:true});
      return bytes;
    } catch (err) {
      if (err.permanent || attempt >= 3) throw err;
      await delay(400 * attempt);
    }
  }
}
async function index(shard) {
  const path = join(local, shard + '.json');
  const raw = existsSync(path) ? readFileSync(path) : await download(prefix + shard + '.json', 65536);
  if (digest(raw) !== shard) throw Error('Corrupt JLPT index ' + shard);
  return JSON.parse(raw).clips;
}
export function lookupKeys(text) {
  const reading = digest('reading\n' + text), sentence = digest('sentence\n' + text);
  return [['reading',reading],['dictation',reading],['sentence',sentence]].map(([kind,key]) => {
    const list = roots[kind];
    return {kind, key, shard:list[Math.floor(parseInt(key.slice(0,3),16)*list.length/4096)]};
  });
}
export function validJlptPath(text, path, sha256) {
  return /^[a-f0-9]{64}$/.test(sha256) && lookupKeys(text).some(({key,shard}) =>
    path === 'v2/' + shard + '/' + key + '--' + sha256 + '.mp3');
}
// Only a verified negative lookup permits synthesis. A broken catalogue is
// different from a missing phrase, even on a restart.
export async function findJlpt(text) {
  for (const {kind, key, shard} of lookupKeys(text)) {
    if (kind !== 'sentence' && !/^[ぁ-ゖゝゞゟァ-ヺー・ヽヾｦ-ﾟ〜～＝。、？！「」]{1,100}$/u.test(text)) continue;
    if (!cache.has(shard)) cache.set(shard, index(shard));
    const row = (await cache.get(shard))[key];
    if (!row) continue;
    const [offset, bytes, sha256] = row;
    const path = 'v2/' + shard + '/' + key + '--' + sha256 + '.mp3';
    if (!validJlptPath(text, path, sha256) || !Number.isSafeInteger(offset) || offset < 0 ||
        !Number.isSafeInteger(bytes) || bytes < 512 || bytes > 262144) throw Error('Invalid JLPT range');
    return {provider:'jlpt', path, text, bytes, sha256, url:JLPT+path};
  }
}
