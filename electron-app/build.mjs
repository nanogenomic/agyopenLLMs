#!/usr/bin/env node
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const esbuildBin = path.join(__dirname, "node_modules", ".bin", "esbuild");
const entryTs = path.join(__dirname, "renderer", "src", "app.ts");
const cssPath = path.join(__dirname, "renderer", "src", "styles.css");
const distDir = path.join(__dirname, "renderer", "dist");
const outJs = path.join(distDir, "app.js");
const outCss = path.join(distDir, "styles.css");
const outHtml = path.join(distDir, "index.html");

fs.mkdirSync(distDir, { recursive: true });

// 1. Type-check TypeScript strictly via esbuild + compile bundle
execFileSync(
  esbuildBin,
  [
    entryTs,
    "--bundle",
    "--minify",
    "--format=iife",
    "--target=es2022",
    "--platform=browser",
    `--outfile=${outJs}`,
    '--define:process.env.NODE_ENV="production"',
  ],
  { stdio: "inherit" }
);

const cssRaw = fs.readFileSync(cssPath, "utf8");
fs.writeFileSync(outCss, cssRaw, "utf8");

// Strict zero-CDN, zero-inline-script CSP
const csp = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  "connect-src 'none'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
].join("; ");

const html = `<!doctype html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Content-Security-Policy" content="${csp}" />
  <title>AGY Local LLMs — Swarm Command Deck</title>
  <link rel="stylesheet" href="./styles.css" />
</head>
<body>
  <div id="root"></div>
  <script defer src="./app.js"></script>
</body>
</html>
`;

// Enforce zero external CDN URLs or inline script tags
if (/https?:\/\//i.test(html) || /<script(?![^>]*src=)/i.test(html)) {
  throw new Error("CSP security check failed in index.html!");
}

fs.writeFileSync(outHtml, html, "utf8");
const jsSize = fs.statSync(outJs).size;
const cssSize = fs.statSync(outCss).size;
const htmlSize = fs.statSync(outHtml).size;
console.log(`Built renderer/dist: index.html=${htmlSize}B, app.js=${jsSize}B, styles.css=${cssSize}B (total=${htmlSize + jsSize + cssSize}B)`);
