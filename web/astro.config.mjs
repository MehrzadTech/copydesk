// @ts-check
import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';

// Static site: every page is plain HTML at build time, so Cloudflare Pages
// (or any static host) serves it with no server code.
export default defineConfig({
  site: 'https://copydesk.mehrzad.pk',
  output: 'static',
  trailingSlash: 'ignore',
  build: { format: 'directory' },
  integrations: [sitemap({ filter: (page) => !/\/(admin|account)(\/.*)?$/.test(page) })],
});
