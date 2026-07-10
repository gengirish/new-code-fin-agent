import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import sharp from "sharp";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(__dirname, "..");
const iconsDir = path.join(root, "public", "icons");
const svgPath = path.join(root, "app", "icon.svg");

const sizes = [
  { name: "icon-192.png", size: 192, maskable: false },
  { name: "icon-512.png", size: 512, maskable: false },
  { name: "icon-maskable-512.png", size: 512, maskable: true },
];

await mkdir(iconsDir, { recursive: true });

const svg = await readFile(svgPath);

for (const { name, size, maskable } of sizes) {
  const canvas = maskable ? Math.round(size * 0.8) : size;
  const padding = maskable ? Math.round((size - canvas) / 2) : 0;

  let pipeline = sharp(svg).resize(canvas, canvas, { fit: "contain", background: "#0a0c0f" });

  if (maskable) {
    pipeline = sharp({
      create: {
        width: size,
        height: size,
        channels: 4,
        background: "#0a0c0f",
      },
    }).composite([{ input: await pipeline.png().toBuffer(), top: padding, left: padding }]);
  }

  await writeFile(path.join(iconsDir, name), await pipeline.png().toBuffer());
}

await writeFile(
  path.join(iconsDir, "apple-touch-icon.png"),
  await sharp(svg).resize(180, 180, { fit: "contain", background: "#0a0c0f" }).png().toBuffer(),
);

console.log("Generated PWA icons in public/icons/");
