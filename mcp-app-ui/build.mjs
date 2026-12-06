#!/usr/bin/env node
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const esbuildBin = path.join(
  __dirname,
  "node_modules",
  "@esbuild",
  "linux-x64",
  "bin",
  "esbuild"
);
const entryTs = path.join(__dirname, "src", "app.ts");
const cssPath = path.join(__dirname, "src", "styles.css");
const distDir = path.join(__dirname, "dist");
const outHtml = path.join(distDir, "dashboard.html");

fs.mkdirSync(distDir, { recursive: true });

const jsBundle = execFileSync(
  esbuildBin,
  [
    entryTs,
    "--bundle",
    "--minify",
    "--format=iife",
    "--target=es2022",
    "--platform=browser",
    "--define:process.env.NODE_ENV=\"production\"",
  ],
  { encoding: "utf8", maxBuffer: 20 * 1024 * 1024 }
);

const cssRaw = fs.readFileSync(cssPath, "utf8");
// Escape any closing script tag sequence inside the inlined JS bundle
const safeJs = jsBundle.replace(/<\/script/gi, "<\\/script");

const html = `<!doctype html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Local LLM Swarm</title>
  <style>${cssRaw}</style>
</head>
<body>
  <div id="root"></div>
  <script>${safeJs}</script>
</body>
</html>
`;

// Verify zero external CDN scripts/links for strict SEP-1865 CSP compliance
if (/<script[^>]+src\s*=\s*["']https?:/i.test(html) || /<link[^>]+href\s*=\s*["']https?:/i.test(html)) {
  throw new Error("CSP violation: external http(s) script/link found in dashboard.html!");
}

fs.writeFileSync(outHtml, html, "utf8");
console.log(`Built ${outHtml} (${Buffer.byteLength(html, "utf8")} bytes)`);
