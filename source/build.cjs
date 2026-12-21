const fs = require('fs')
const js = require('esbuild').buildSync({
  entryPoints: ['source/engine.js'],
  bundle: true,
  minify: true,
  write: false,
}).outputFiles[0].text
if (/<\/script/i.test(js)) throw Error('script terminator')
fs.writeFileSync(
  'View.html',
  fs.readFileSync('source/index.html', 'utf8').replace('</html>', '') +
    '<script>' +
    js +
    '</script></html>',
)
