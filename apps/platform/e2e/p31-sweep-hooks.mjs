import { chromium } from "@playwright/test";
// Keep the stock sweep's bootstrap on its requested screen. My Day's snapshot
// worker requires an independently committed connection, while this fixture's
// entire schema intentionally lives in a rollback transaction. Task requests,
// authentication, SSE and all visual detectors run without stubs.
const launch = chromium.launch.bind(chromium);
chromium.launch = async (options) => {
  const browser = await launch(options);
  const open = browser.newPage.bind(browser);
  browser.newPage = async (options) => {
    const page = await open(options);
    await page.route(
      (process.env.BASE || "http://127.0.0.1:13168") + "/",
      (route) =>
        route.fulfill({ status: 302, headers: { location: "/tasks" } }),
    );
    return page;
  };
  return browser;
};
