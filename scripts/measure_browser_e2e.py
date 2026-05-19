#!/usr/bin/env python3
"""Measure browser-observed upload->preview latency using Playwright.

Usage:
  python scripts/measure_browser_e2e.py --base-url http://localhost:5600 --files file1.fits file2.fits --out results.json

Requirements:
  pip install playwright
  playwright install

This script runs a headless browser, uploads each FITS via the site's file input,
and measures time from selecting the file to receiving the preview image response.
Outputs JSON and CSV summary files.
"""

import argparse
import json
import csv
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def measure_once(page, file_path, timeout_ms=120000):
    start = time.time()

    # wait for the upload POST and preview GET responses
    upload_pred = lambda r: r.url.endswith('/api/v1/uploads/fits') and r.request.method == 'POST'
    preview_pred = lambda r: '/api/v1/runs/' in r.url and '/preview' in r.url and r.status == 200

    with page.expect_response(upload_pred, timeout=timeout_ms) as upload_info:
        page.set_input_files('input[type=file]', str(file_path))
    upload_response = upload_info.value
    upload_time = time.time() - start

    with page.expect_response(preview_pred, timeout=timeout_ms) as preview_info:
        # wait for the preview response triggered by background pipeline
        pass
    preview_response = preview_info.value
    preview_time = time.time() - start

    # attempt to get body size
    try:
        body = preview_response.body()
        size = len(body) if body is not None else None
    except Exception:
        size = None

    return dict(file=str(file_path), upload_s=upload_time, preview_s=preview_time, preview_url=preview_response.url, preview_bytes=size)


def main():
    p = argparse.ArgumentParser(description='Browser E2E FITS upload->preview measurement')
    p.add_argument('--base-url', default='http://localhost:5600', help='Frontend base URL')
    p.add_argument('--files', nargs='+', required=True, help='FITS files to upload (in order)')
    p.add_argument('--out', default='measure_browser_e2e_results.json', help='Output JSON filename')
    p.add_argument('--timeout', type=int, default=120000, help='Per-file timeout in ms')
    args = p.parse_args()

    files = [Path(f).expanduser().resolve() for f in args.files]
    for f in files:
        if not f.exists():
            raise SystemExit(f"File not found: {f}")

    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        page.goto(args.base_url, wait_until='networkidle')

        for f in files:
            print(f"Uploading {f.name} ...")
            try:
                # Home page contains the upload input; each upload redirects to dashboard/main.
                # Navigate back before each measurement to emulate a fresh user upload.
                page.goto(args.base_url, wait_until='networkidle')
                rec = measure_once(page, f, timeout_ms=args.timeout)
            except Exception as e:
                print(f"Error measuring {f.name}: {e}")
                rec = dict(file=str(f), error=str(e))
            print(f"  preview in {rec.get('preview_s')}")
            results.append(rec)
            # small pause
            time.sleep(0.5)

        browser.close()

    out_json = Path(args.out)
    out_csv = out_json.with_suffix('.csv')
    with out_json.open('w', encoding='utf-8') as fh:
        json.dump(results, fh, indent=2)

    with out_csv.open('w', newline='', encoding='utf-8') as cf:
        writer = csv.writer(cf)
        writer.writerow(['file', 'upload_s', 'preview_s', 'preview_bytes', 'preview_url'])
        for r in results:
            writer.writerow([r.get('file'), r.get('upload_s'), r.get('preview_s'), r.get('preview_bytes'), r.get('preview_url')])

    print(f"Wrote {out_json} and {out_csv}")


if __name__ == '__main__':
    main()
