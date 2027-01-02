// Each language has the same texts, and each text takes the same values.
const assert = require("node:assert/strict");
const fs = require("node:fs");

const { en, ...others } = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const names = (text) => [...text.matchAll(/\{(\w+)\}/g)].map(([, name]) => name).sort();

for (const [language, texts] of Object.entries(others)) {
  assert.deepEqual(Object.keys(texts), Object.keys(en), language);
  for (const [key, text] of Object.entries(texts)) {
    assert.notEqual(text.trim(), "", `${language}: ${key}`);
    assert.deepEqual(names(text), names(en[key]), `${language}: ${key}`);
  }
}
