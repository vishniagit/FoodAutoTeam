// NODE_OPTIONS=--require <this file>; PW and BASE must name the private V1 stand.
// Facts stay real; external thumbnails use a local pixel fixture.
if (!/^http:\/\/127\.0\.0\.[12]:13178$/.test(process.env.BASE || ''))
  throw new Error('V1 ui-check requires its own loopback BASE');
const playwright = require(process.env.PW);
const launch = playwright.chromium.launch.bind(playwright.chromium);
playwright.chromium.launch = async options => {
  const browser = await launch(options);
  const newPage = browser.newPage.bind(browser);
  browser.newPage = async options => {
    const page = await newPage({...options, serviceWorkers: 'block'});
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin === process.env.BASE || ['blob:', 'data:'].includes(url.protocol)) return route.continue();
      if (route.request().resourceType() === 'image') return route.fulfill({status:200, contentType:'image/png', body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aD1sAAAAASUVORK5CYII=', 'base64')});
      return route.abort();
    });
    return page;
  };
  return browser;
};
