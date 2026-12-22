const {mkdirSync, writeFileSync} = require('node:fs');
const {resolve} = require('node:path');
const Metro = require('metro');
const config = require('./metro.config');

async function bundle() {
  const output = resolve(__dirname, 'android/build/generated/campo');
  mkdirSync(output, {recursive: true});
  const {code} = await Metro.runBuild(config, {
    entry: 'index.js', platform: 'android', minify: true, dev: false, sourceMap: false,
  });
  writeFileSync(resolve(output, 'index.android.bundle'), code);
}
bundle().catch(error => {console.error(error); process.exitCode = 1;});
