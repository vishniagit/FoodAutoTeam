const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const {chromium} = require(process.env.PW);

const directory = process.argv[2] || resolve(__dirname, '../../apps/platform/src/ui');
const styles = ['tokens.css', 'directions.tokens.css', 'personalization.tokens.css']
  .map(file => readFileSync(resolve(directory, file), 'utf8').replace(/@import[^;]+;/g, ''));

async function main() {
  const browser = await chromium.launch({executablePath:process.env.CH, args:['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage();
    await page.setContent(`<style>${styles.join('\n')}</style><i></i>`);
    const rows = await page.evaluate(() => {
      const surfaces = ['--surface', '--bg', '--surface-elevated', '--surface-hover'];
      const roles = [
        {label:'secondary text / chart labels', ink:'--muted', surfaces},
        {label:'tertiary text', ink:'--label-tertiary', surfaces:surfaces.slice(0, 3)},
        ...['serious', 'danger', 'warning'].map(role => ({
          label:role, ink:`--${role}`, surfaces:[...surfaces, `--${role}-soft`],
        })),
      ];
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 1;
      const context = canvas.getContext('2d', {willReadFrequently:true});
      const sample = document.querySelector('i');
      function paint(token) {
        sample.style.color = `var(${token})`;
        context.fillStyle = getComputedStyle(sample).color;
        context.fillRect(0, 0, 1, 1);
      }
      function luminance() {
        const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
        const linear = [r, g, b].map(channel => channel / 255)
          .map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
      }
      const results = [];
      for (const direction of ['a', 'b']) for (const theme of ['light', 'dark']) {
        Object.assign(document.documentElement.dataset, {direction, theme});
        for (const role of roles) for (const surface of role.surfaces) {
          context.clearRect(0, 0, 1, 1);
          paint('--surface');
          paint(surface);
          const background = luminance();
          paint(role.ink);
          const foreground = luminance();
          const ratio = (Math.max(background, foreground) + 0.05) / (Math.min(background, foreground) + 0.05);
          results.push({theme, direction, label:role.label, surface, ratio});
        }
      }
      return results;
    });
    console.log('theme\tdirection\trole\tsurface\tratio\tWCAG AA');
    for (const row of rows) {
      const pass = row.ratio >= 4.5;
      console.log([row.theme, row.direction, row.label, row.surface, row.ratio.toFixed(3), pass ? 'PASS' : 'FAIL'].join('\t'));
      if (!pass) process.exitCode = 1;
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
