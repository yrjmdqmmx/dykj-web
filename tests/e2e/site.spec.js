const { test, expect } = require("@playwright/test");
const { collectBrowserErrors } = require("./helpers");

test.describe("static homepage", () => {
  test("desktop and mobile render a readable corporate hero without scrolly assets or overflow", async ({ page }) => {
    const dynamicRequests = [];
    const browserErrors = collectBrowserErrors(page);
    page.on("request", (request) => {
      if (/\/(?:assets\/scrolly|assets\/pump-seq|js\/(?:company|pump)-scrolly)/.test(request.url())) {
        dynamicRequests.push(request.url());
      }
    });

    await page.goto("/index.html");
    const hero = page.locator(".corporate-hero");
    const image = hero.locator("img[src='assets/img/hero-helium.jpg']");
    await expect(hero).toHaveCount(1);
    await expect(hero.getByRole("heading", { level: 1 })).toContainText("真空领域全方位整合服务");
    await expect(hero.locator(".corporate-actions a[href='business.html']")).toBeVisible();
    await expect(hero.locator(".corporate-actions a[href='contact.html']")).toBeVisible();
    await expect(image).toBeVisible();
    await expect(page.locator(".company-scrolly, .company-act, picture, canvas")).toHaveCount(0);

    const layout = await page.evaluate(() => ({
      innerWidth: window.innerWidth,
      scrollWidth: document.documentElement.scrollWidth,
      heroHeight: document.querySelector(".corporate-hero").getBoundingClientRect().height,
      imageWidth: document.querySelector(".corporate-hero img").getBoundingClientRect().width,
      imageHeight: document.querySelector(".corporate-hero img").getBoundingClientRect().height,
      imageNaturalWidth: document.querySelector(".corporate-hero img").naturalWidth,
      runtime: window.__COMPANY_SCROLLY__
    }));
    expect(layout.scrollWidth).toBeLessThanOrEqual(layout.innerWidth);
    expect(layout.heroHeight).toBeGreaterThan(0);
    expect(layout.imageWidth).toBeGreaterThan(0);
    expect(layout.imageHeight).toBeGreaterThan(0);
    expect(layout.imageNaturalWidth).toBeGreaterThan(0);
    expect(layout.runtime).toBeUndefined();
    expect(dynamicRequests).toEqual([]);
    expect(browserErrors).toEqual([]);
  });
});

const ICP_NUMBER = "京ICP备2026049830号-1";
const PSB_NUMBER = "京公网安备11010802049956号";
const PSB_URL = "https://beian.mps.gov.cn/#/query/webSearch?code=11010802049956";
const footerPages = [
  "/index.html",
  "/about.html",
  "/business.html",
  "/brands.html",
  "/cases.html",
  "/contact.html",
  "/404.html"
];

function overlaps(a, b) {
  return a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5;
}

function centerY(box) {
  return (box.top + box.bottom) / 2;
}

function footerBoxes(page) {
  return page.evaluate(() => {
    const box = (element) => {
      if (!element) return null;
      const { left, right, top, bottom, width, height } = element.getBoundingClientRect();
      return { left, right, top, bottom, width, height };
    };
    const bottom = document.querySelector(".footer-bottom");
    const link = bottom.querySelector("a.footer-psb");
    return {
      innerWidth: window.innerWidth,
      scrollWidth: document.documentElement.scrollWidth,
      bottom: box(bottom),
      bottomContentRight: bottom.getBoundingClientRect().right - parseFloat(getComputedStyle(bottom).paddingRight),
      copyright: box(bottom.firstElementChild),
      filings: box(bottom.querySelector(".footer-filings")),
      icp: box(bottom.querySelector("a[data-config='icp']")),
      psb: box(link),
      badge: box(link.querySelector("img")),
      label: box(link.querySelector("span[data-config='psb']")),
      backtop: box(document.getElementById("backtop"))
    };
  });
}

test.describe("footer filing links", () => {
  for (const path of footerPages) {
    test(`${path} shows ICP and PSB filings together without overlap or overflow`, async ({ page, baseURL }) => {
      // 联系页的地图 SDK 与页脚无关；拦截外部请求以保持测试确定性。
      await page.route("https://webapi.amap.com/**", (route) => route.abort());
      await page.goto(path);

      const filings = page.locator(".footer-bottom > .footer-filings");
      const icp = filings.locator("a[data-config='icp']");
      const psb = filings.locator("a.footer-psb");
      const badge = psb.locator("img").first();
      await filings.scrollIntoViewIfNeeded();

      await expect(filings).toHaveCount(1);
      await expect(icp).toHaveText(ICP_NUMBER);
      await expect(icp).toHaveAttribute("href", "https://beian.miit.gov.cn/");
      await expect(psb).toHaveText(PSB_NUMBER);
      await expect(psb).toHaveAccessibleName(PSB_NUMBER);
      await expect(psb).toHaveAttribute("href", PSB_URL);
      await expect(psb).toHaveAttribute("target", "_blank");
      await expect(psb).toHaveAttribute("rel", "noopener noreferrer");
      await expect(badge).toBeVisible();
      await expect.poll(() => badge.evaluate((image) => image.complete && image.naturalWidth)).toBe(62);
      expect(await badge.evaluate((image) => image.currentSrc)).toBe(new URL("/assets/brand/mps-beian.png", baseURL).href);

      const layout = await footerBoxes(page);

      expect(layout.scrollWidth).toBeLessThanOrEqual(layout.innerWidth);
      expect(layout.badge.width).toBeCloseTo(16, 0);
      expect(layout.badge.height).toBeCloseTo(16, 0);
      expect(layout.badge.right).toBeLessThanOrEqual(layout.label.left);
      expect(layout.label.left - layout.badge.right).toBeLessThanOrEqual(8);
      expect(Math.abs(centerY(layout.badge) - centerY(layout.label))).toBeLessThanOrEqual(1.5);

      for (const name of ["copyright", "icp", "psb"]) {
        expect(layout[name].left, `${name} clipped on the left`).toBeGreaterThanOrEqual(layout.bottom.left - 0.5);
        expect(layout[name].right, `${name} clipped on the right`).toBeLessThanOrEqual(layout.bottom.right + 0.5);
      }
      expect(overlaps(layout.copyright, layout.icp)).toBe(false);
      expect(overlaps(layout.copyright, layout.psb)).toBe(false);
      expect(overlaps(layout.icp, layout.psb)).toBe(false);

      const sameRow = Math.abs(centerY(layout.icp) - centerY(layout.psb)) <= 2;
      if (sameRow) expect(layout.icp.right).toBeLessThan(layout.psb.left);
      else expect(layout.psb.top).toBeGreaterThanOrEqual(layout.icp.bottom - 0.5);

      if (layout.innerWidth >= 1024) {
        expect(sameRow).toBe(true);
        expect(Math.abs(centerY(layout.copyright) - centerY(layout.filings))).toBeLessThanOrEqual(2);
        expect(layout.copyright.right).toBeLessThan(layout.filings.left);
        expect(layout.filings.right).toBeCloseTo(layout.bottomContentRight, 0);
      }

      // 滚到底部后，固定的「回到顶部」按钮不得压住版权或任一备案链接（404 页无该按钮）。
      const backtop = page.locator("#backtop");
      if (await backtop.count()) {
        await page.evaluate(() => window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" }));
        await expect(backtop).toHaveClass(/\bshow\b/);
        await expect.poll(() => backtop.evaluate((element) => {
          const style = getComputedStyle(element);
          return `${style.opacity}|${style.transform}`;
        })).toBe("1|none");
        const atBottom = await footerBoxes(page);
        for (const name of ["copyright", "icp", "psb"]) {
          expect(overlaps(atBottom.backtop, atBottom[name]), `back-to-top button covers ${name}`).toBe(false);
        }
      }
    });
  }
});
