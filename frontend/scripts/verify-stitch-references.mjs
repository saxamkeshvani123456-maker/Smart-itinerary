import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { chromium } from "@playwright/test";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../..");
const SCREENS_DIR = path.join(REPO_ROOT, "stitch-exports", "screens");
const OUT_DIR = path.join(REPO_ROOT, "stitch-exports", "reference-screenshots");
const RESPONSIVE_DIR = path.join(OUT_DIR, "responsive");
const REPORT_OUT =
  process.env.STITCH_RENDER_REPORT_PATH ||
  path.join(OUT_DIR, "render-audit.json");

const SCREENS = [
  {
    id: "01-landing",
    folder: "1a._landing_page_amber_fort_dawn",
    title: "1. Landing Page — Amber Fort Dawn",
  },
  {
    id: "02-trip-planner",
    folder: "2._smart_trip_planner",
    title: "2. Smart Trip Planner",
  },
  {
    id: "03-travel-preferences",
    folder: "3._travel_preferences",
    title: "3. Travel Preferences",
  },
  {
    id: "04-review-journey",
    folder: "4._review_your_journey",
    title: "4. Review Your Journey",
  },
  {
    id: "05-generation",
    folder: "5._crafting_your_journey_ai_loading",
    title: "5. Crafting Your Journey",
  },
  {
    id: "06-itinerary-results",
    folder: "6._generated_itinerary_results",
    title: "6. Generated Itinerary Results",
  },
  {
    id: "07-attractions-gallery",
    folder: "7._attractions_photo_galleries",
    title: "7. Attractions & Photo Galleries",
  },
  {
    id: "08-my-trips",
    folder: "8._my_trips_travel_journal",
    title: "8. My Trips — Travel Journal",
  },
];

const ALLOWED_HTTPS_PREFIXES = [
  "https://cdn.tailwindcss.com",
  "https://fonts.googleapis.com",
  "https://fonts.gstatic.com",
  "https://lh3.googleusercontent.com/aida/",
];

function isPermittedUrl(urlString) {
  if (urlString.startsWith("file://")) {
    const filePath = fileURLToPath(urlString);
    return filePath.startsWith(SCREENS_DIR);
  }
  return ALLOWED_HTTPS_PREFIXES.some((prefix) => urlString.startsWith(prefix));
}

async function auditScreen(browser, screen) {
  const htmlPath = path.join(SCREENS_DIR, screen.folder, "code.html");
  const fileUrl = pathToFileURL(htmlPath).href;

  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    ignoreHTTPSErrors: false,
  });

  const failedRequests = [];
  const blockedRequests = [];
  const consoleErrors = [];
  const pageErrors = [];

  await context.route("**/*", (route) => {
    const url = route.request().url();
    if (isPermittedUrl(url)) {
      return route.continue();
    }
    blockedRequests.push(url);
    return route.abort();
  });

  const page = await context.newPage();
  page.on("requestfailed", (req) => {
    failedRequests.push({
      url: req.url(),
      reason: req.failure()?.errorText || "failed",
    });
  });
  page.on("response", (res) => {
    if (res.status() >= 400) {
      failedRequests.push({
        url: res.url(),
        reason: `HTTP ${res.status()}`,
      });
    }
  });
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });

  await page.goto(fileUrl, { waitUntil: "networkidle", timeout: 45000 });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(850);

  const metrics1280 = await page.evaluate(() => {
    const imgs = Array.from(document.querySelectorAll("img")).map((img) => ({
      alt: img.alt,
      src: img.getAttribute("src") || "",
      complete: img.complete,
      naturalWidth: img.naturalWidth,
      naturalHeight: img.naturalHeight,
    }));
    const fonts = Array.from(document.fonts).map((f) => ({
      family: f.family,
      status: f.status,
    }));
    const h1 = document.querySelector("h1");
    return {
      title: document.title,
      scrollHeight: document.documentElement.scrollHeight,
      overflowX1280:
        document.documentElement.scrollWidth > window.innerWidth,
      scrollWidth1280: document.documentElement.scrollWidth,
      h1FontFamily: h1 ? getComputedStyle(h1).fontFamily : null,
      bodyFontFamily: getComputedStyle(document.body).fontFamily,
      bodyBg: getComputedStyle(document.body).backgroundColor,
      imagesTotal: imgs.length,
      brokenImages: imgs.filter((i) => !i.complete || i.naturalWidth === 0),
      loadedFontsCount: fonts.filter((f) => f.status === "loaded").length,
    };
  });

  const desktopOut = path.join(OUT_DIR, `${screen.id}.png`);
  await page.screenshot({ path: desktopOut, fullPage: true });

  // Tablet 768px check & capture
  await page.setViewportSize({ width: 768, height: 1024 });
  await page.waitForTimeout(250);
  const overflowX768 = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  await page.screenshot({
    path: path.join(RESPONSIVE_DIR, `${screen.id}-tablet-768.png`),
    fullPage: true,
  });

  // Mobile 390px check & capture
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(250);
  const overflowX390 = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  await page.screenshot({
    path: path.join(RESPONSIVE_DIR, `${screen.id}-mobile-390.png`),
    fullPage: true,
  });

  await context.close();

  return {
    id: screen.id,
    title: screen.title,
    htmlPath: path.relative(REPO_ROOT, htmlPath).replace(/\\/g, "/"),
    screenshotPath: path.relative(REPO_ROOT, desktopOut).replace(/\\/g, "/"),
    metrics: {
      ...metrics1280,
      overflowX768,
      overflowX390,
    },
    blockedRequests,
    failedRequests,
    consoleErrors,
    pageErrors,
  };
}

async function main() {
  await fs.mkdir(OUT_DIR, { recursive: true });
  await fs.mkdir(RESPONSIVE_DIR, { recursive: true });

  const browser = await chromium.launch({ channel: "chrome", headless: true });
  const results = [];
  try {
    for (const screen of SCREENS) {
      const entry = await auditScreen(browser, screen);
      results.push(entry);
      console.log(
        `Rendered ${entry.id}: imgs=${entry.metrics.imagesTotal}, broken=${entry.metrics.brokenImages.length}, fontsLoaded=${entry.metrics.loadedFontsCount}, overflow(1280/768/390)=${entry.metrics.overflowX1280}/${entry.metrics.overflowX768}/${entry.metrics.overflowX390}`,
      );
    }
  } finally {
    await browser.close();
  }

  await fs.writeFile(REPORT_OUT, JSON.stringify(results, null, 2), "utf8");
  console.log(`Audit JSON written to ${REPORT_OUT}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
