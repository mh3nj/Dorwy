/**
 * Rasterizes desktop/dorwy.svg (the current brand mark) into
 * desktop/dorwy.png using sharp (installed as a dev tool), so the
 * icon regeneration script (scripts/gen_icons.py) has a PNG source.
 */
import sharp from "sharp";
import { readFileSync, writeFileSync } from "fs";

const svgPath = "dorwy.svg";
const outPath = "dorwy.png";

const svg = readFileSync(svgPath);
const info = await sharp(svg).metadata();
const size = info.width || info.height || 1200;
const buffer = await sharp(svg).resize(size, size).png().toBuffer();
writeFileSync(outPath, buffer);
console.log(`wrote ${outPath} (${size}x${size})`);
