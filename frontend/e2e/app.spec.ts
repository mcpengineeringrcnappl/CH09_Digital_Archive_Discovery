import { expect, test } from '@playwright/test'

test('catalogue pages are bounded, private and stable across keyset traversal', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: /Find the record/ })).toBeVisible()
  await page.getByLabel('Catalogue query').fill('weather')
  await page.getByLabel('Records per page').selectOption('5')
  await page.getByRole('button', { name: 'Search archive' }).click()
  await expect(page.getByRole('region', { name: 'Archive catalogue results' })).toBeVisible()
  await expect(page.locator('.archive-record')).toHaveCount(5)
  const results = page.getByRole('region', { name: 'Archive catalogue results' })
  await expect(results.getByText('cacheScope: private')).toBeVisible()
  await expect(results.getByText('ttlMs: 0')).toBeVisible()
  const firstIds = await page.locator('.record-id').allTextContents()
  await page.getByRole('button', { name: 'Next page' }).click()
  await expect(page.getByText(/PAGE 2/)).toBeVisible()
  const secondIds = await page.locator('.record-id').allTextContents()
  expect(new Set([...firstIds, ...secondIds]).size).toBe(firstIds.length + secondIds.length)
  await page.locator('.archive-record').first().click()
  await expect(page.getByRole('region', { name: 'Archive record metadata' })).toBeVisible()
  await expect(page.getByText('ttlMs: 30000')).toBeVisible()
})

test('opaque cursors reject tampering, query changes and other principals/workspaces', async ({ request }) => {
  const endpoint = 'http://localhost:8009/api/v1/catalogue?workspace_id=archive-east&query=weather&limit=5'
  const first = await request.get(endpoint, { headers: { Authorization: 'Bearer demo-archivist' } })
  expect(first.status()).toBe(200)
  const cursor = (await first.json()).nextCursor as string
  const suffix = `&cursor=${encodeURIComponent(cursor)}`
  const tampered = `${cursor.slice(0, -1)}${cursor.endsWith('A') ? 'B' : 'A'}`
  const changedToken = await request.get(`${endpoint}&cursor=${encodeURIComponent(tampered)}`, { headers: { Authorization: 'Bearer demo-archivist' } })
  expect(changedToken.status()).toBe(422)
  const otherPrincipal = await request.get(`${endpoint}${suffix}`, { headers: { Authorization: 'Bearer demo-researcher' } })
  expect(otherPrincipal.status()).toBe(422)
  const otherWorkspace = await request.get(`http://localhost:8009/api/v1/catalogue?workspace_id=archive-west&query=weather&limit=5${suffix}`, { headers: { Authorization: 'Bearer demo-archivist' } })
  expect(otherWorkspace.status()).toBe(422)
  const otherQuery = await request.get(`http://localhost:8009/api/v1/catalogue?workspace_id=archive-east&query=maps&limit=5${suffix}`, { headers: { Authorization: 'Bearer demo-archivist' } })
  expect(otherQuery.status()).toBe(422)
})

test('MCP discovery, API Explorer, Swagger and learning topics work', async ({ page }) => {
  await page.goto('/capabilities')
  await expect(page.getByRole('heading', { name: 'Archive capabilities' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'catalogue search' })).toBeVisible()
  await page.goto('/api')
  await expect(page.getByText(/Digital Archive Discovery API/i)).toBeVisible()
  await expect(page.getByText('/api/v1/catalogue').first()).toBeVisible()
  await page.goto('/docs/')
  await expect(page.locator('.swagger-ui .opblock').first()).toBeVisible()
  await page.goto('/quiz')
  await expect(page.locator('.quiz-question')).toHaveCount(7)
})

test('workspace isolation and mobile layouts remain bounded', async ({ page, request }) => {
  await page.goto('/')
  await page.getByLabel('Demo identity').selectOption('demo-researcher')
  await expect(page.getByLabel('Archive workspace').locator('option')).toHaveCount(1)
  const denied = await request.get('http://localhost:8009/api/v1/collections?workspace_id=archive-west', {
    headers: { Authorization: 'Bearer demo-researcher' },
  })
  expect(denied.status()).toBe(403)
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: 900 })
    for (const route of ['/', '/capabilities', '/history', '/knowledge/pagination', '/knowledge/opaque-cursors', '/knowledge/private-scope', '/quiz', '/api']) {
      await page.goto(route)
      await expect(page.locator('h1').first()).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), `${route} overflows at ${width}px`).toBe(false)
    }
  }
  expect(await page.locator('.sidebar-bottom a').last().textContent()).toContain('Check My Understanding')
})
