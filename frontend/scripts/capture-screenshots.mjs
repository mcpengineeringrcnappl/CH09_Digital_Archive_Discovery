import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'

const base = process.env.WORKBENCH_URL ?? 'http://localhost:5182'
const output = resolve('../docs/screenshots')
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1, reducedMotion: 'reduce' })
const failures = []
page.on('pageerror', (error) => failures.push(error.message))

async function capture(route, file, fullPage = true) {
  if (route) await page.goto(`${base}${route}`, { waitUntil: 'networkidle' })
  await page.locator('h1').first().waitFor()
  const style = fullPage ? await page.addStyleTag({ content: '.topbar{position:static!important;backdrop-filter:none!important}' }) : null
  await page.screenshot({ path: resolve(output, file), fullPage, animations: 'disabled' })
  if (style) await style.evaluate((element) => element.remove())
  console.log(`Captured ${file}`)
}

try {
  await capture('/', '01-archive-browser.png')
  await page.getByLabel('Catalogue query').fill('weather')
  await page.getByLabel('Records per page').selectOption('5')
  await page.getByRole('button', { name: 'Search archive' }).click()
  await page.getByRole('region', { name: 'Archive catalogue results' }).waitFor()
  await capture(null, '02-catalogue-page-one.png')
  await page.getByRole('button', { name: 'Next page' }).click()
  await page.getByText(/PAGE 2/).waitFor()
  await capture(null, '03-catalogue-page-two.png')
  await page.locator('.archive-record').first().click()
  await page.getByRole('region', { name: 'Archive record metadata' }).waitFor()
  await capture(null, '04-private-record-metadata.png')
  await capture('/capabilities', '05-mcp-capabilities.png')
  await capture('/knowledge/pagination', '06-pagination-learning.png')
  await capture('/knowledge/opaque-cursors', '07-opaque-cursors-learning.png')
  await capture('/knowledge/cache-hints', '08-cache-hints-learning.png')
  await capture('/knowledge/private-scope', '09-private-scope-learning.png')
  await capture('/knowledge/conformance', '10-conformance-learning.png')
  await capture('/quiz', '11-check-understanding.png')
  await capture('/api', '12-api-explorer.png')
  await page.goto(`${base}/docs/`, { waitUntil: 'networkidle' })
  await page.locator('.swagger-ui .opblock').first().waitFor()
  await page.screenshot({ path: resolve(output, '13-swagger.png'), fullPage: true, animations: 'disabled' })
  await page.goto(`${base}/`, { waitUntil: 'networkidle' })
  await page.getByLabel('Demo identity').selectOption('demo-admin')
  await page.getByRole('link', { name: 'Cache policy' }).waitFor()
  await capture('/admin', '14-cache-policy.png')
  await capture('/history', '15-search-history.png')
  await page.setViewportSize({ width: 390, height: 844 })
  await capture('/', '16-archive-mobile.png')
  if (failures.length) throw new Error(`Browser errors: ${failures.join('; ')}`)
} finally {
  await browser.close()
}
