// The tunnel supervises this process over stdio. Scrub before loading DC.
for (const name of Object.keys(process.env)) {
  if (/^CONTROL_PLANE_/i.test(name)) delete process.env[name];
}
await import("./node_modules/@wonderwhy-er/desktop-commander/dist/index.js");
