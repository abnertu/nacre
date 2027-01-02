// The soft masks of masks.py in the colors of the theme. The software renderer
// colors no image, so each color needs a picture of its own. Only the palette of
// the PNG changes, which takes a millisecond; painting one takes a tenth of a
// second.

const digits = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

function checksum(bytes) {
  let crc = -1;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = crc & 1 ? (crc >>> 1) ^ 0xedb88320 : crc >>> 1;
  }

  return ~crc;
}

function base64(bytes) {
  let text = "";
  for (let index = 0; index < bytes.length; index += 3) {
    const group = (bytes[index] << 16) | (bytes[index + 1] << 8) | bytes[index + 2];
    for (const shift of [18, 12, 6, 0]) text += digits[(group >> shift) & 63];
  }

  return text;
}

// The address of a mask in one color, { r, g, b } from 0 to 1. `mask` holds the
// base64 of the file before and after the palette.
function tinted(mask, color) {
  const entry = [color.r, color.g, color.b].map((part) => Math.round(part * 255));
  const palette = [];
  for (let index = 0; index < 256; index++) palette.push(...entry);

  const crc = checksum([0x50, 0x4c, 0x54, 0x45, ...palette]);
  const sum = [24, 16, 8, 0].map((shift) => (crc >>> shift) & 255);

  // The next chunk starts with two zero bytes. They fill the last group.
  return `data:image/png;base64,${mask[0]}${base64([...palette, ...sum, 0, 0])}${mask[1]}`;
}
