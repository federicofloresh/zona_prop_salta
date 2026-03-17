import asyncio
import pandas as pd
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright
from playwright_stealth.stealth import Stealth
import re
import argparse
import random

async def scrape_page(page, url):
    """
    Scrapes a single Zonaprop search results page and returns a list of property data dictionaries.
    """
    print(f"Scraping {url}...")
    try:
        # Navigate to the page with a realistic timeout
        await page.goto(url, wait_until="load", timeout=60000)

        # Wait for potential Cloudflare challenge or dynamic content
        # Random sleep to mimic human behavior
        await asyncio.sleep(random.uniform(8, 12))

        # Check if we are stuck on a challenge page
        title = await page.title()
        if "Just a moment" in title or "security verification" in title.lower():
            print(f"Cloudflare challenge detected on {url}. Data might not be available.")
            return []

        content = await page.content()
        soup = BeautifulSoup(content, 'html.parser')

        # Main listing cards have data-qa="posting-card"
        cards = soup.find_all('div', {'data-qa': 'posting-card'})
        data = []

        for card in cards:
            item = {}

            # Price and Currency extraction
            price_elem = card.find(attrs={'data-qa': 'POSTING_CARD_PRICE'})
            if price_elem:
                price_text = price_elem.get_text().strip()
                item['price_raw'] = price_text
                # Remove thousands separator (.) and use dot for decimals if any
                price_clean = price_text.replace('.', '').replace(',', '.')
                match = re.search(r'([A-Z\$]+)\s?([\d\.]+)', price_clean)
                if match:
                    item['currency'] = match.group(1)
                    item['price'] = float(match.group(2))
                else:
                    item['currency'] = None
                    item['price'] = None

            # Location extraction
            loc_elem = card.find(attrs={'data-qa': 'POSTING_CARD_LOCATION'})
            item['location'] = loc_elem.get_text().strip() if loc_elem else None

            # Neighborhood extraction from location string
            if item['location']:
                parts = [p.strip() for p in item['location'].split(',')]
                # Usually: [Street, Neighborhood, City, Province]
                if len(parts) >= 2:
                    item['neighborhood'] = parts[-2]
                else:
                    item['neighborhood'] = parts[0]

            # Features extraction (Area, Rooms, Bedrooms, etc.)
            features_elem = card.find(attrs={'data-qa': 'POSTING_CARD_FEATURES'})
            if features_elem:
                features_text = features_elem.get_text().strip()
                item['features_raw'] = features_text

                # Regex patterns for typical features on Zonaprop
                tot_area = re.search(r'(\d+)\s?m² tot', features_text)
                cov_area = re.search(r'(\d+)\s?m² cub', features_text)
                rooms = re.search(r'(\d+)\s?amb', features_text)
                bedrooms = re.search(r'(\d+)\s?dorm', features_text)
                bathrooms = re.search(r'(\d+)\s?baño', features_text)
                garages = re.search(r'(\d+)\s?coch', features_text)

                item['total_area'] = int(tot_area.group(1)) if tot_area else None
                item['covered_area'] = int(cov_area.group(1)) if cov_area else None
                item['rooms'] = int(rooms.group(1)) if rooms else None
                item['bedrooms'] = int(bedrooms.group(1)) if bedrooms else None
                item['bathrooms'] = int(bathrooms.group(1)) if bathrooms else None
                item['garages'] = int(garages.group(1)) if garages else None

            # Description snippet
            desc_elem = card.find(attrs={'data-qa': 'POSTING_CARD_DESCRIPTION'})
            item['description'] = desc_elem.get_text().strip() if desc_elem else None

            data.append(item)

        return data
    except Exception as e:
        print(f"Error scraping {url}: {e}")
        return []

async def main(max_pages=2, output_file="zonaprop_salta.csv"):
    async with async_playwright() as p:
        print("Launching browser...")
        browser = await p.chromium.launch(headless=True)
        # Using a modern User-Agent to reduce detection
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()

        # Apply stealth to browser context
        s = Stealth()
        await s.apply_stealth_async(page)

        # Initial navigation to build session/cookies
        print("Initializing session on home page...")
        try:
            await page.goto("https://www.zonaprop.com.ar/", wait_until="load", timeout=60000)
            await asyncio.sleep(random.uniform(3, 5))
        except Exception as e:
            print(f"Initialization error: {e}")

        all_data = []
        # Base URL for Salta properties
        # The pagination pattern typically adds "-pagina-N" before the .html
        base_url = "https://www.zonaprop.com.ar/inmuebles-salta-sa-pagina-{}.html"

        for i in range(1, max_pages + 1):
            url = base_url.format(i) if i > 1 else "https://www.zonaprop.com.ar/inmuebles-salta-sa.html"
            page_data = await scrape_page(page, url)

            if not page_data:
                print(f"Stopping at page {i}: No data found or blocked.")
                break

            all_data.extend(page_data)
            print(f"Collected {len(page_data)} listings from page {i}.")

            # Polite delay between pages
            await asyncio.sleep(random.uniform(5, 10))

        if all_data:
            df = pd.DataFrame(all_data)
            df.to_csv(output_file, index=False, encoding='utf-8-sig')
            print(f"Success! Saved {len(all_data)} listings to {output_file}")
        else:
            print("No data was collected. Please check if you are being blocked by Cloudflare.")

        await browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Zonaprop Scraper for Salta Capital")
    parser.add_argument("--pages", type=int, default=2, help="Maximum number of pages to scrape")
    parser.add_argument("--output", type=str, default="zonaprop_salta.csv", help="Output CSV file name")

    args = parser.parse_args()
    asyncio.run(main(max_pages=args.pages, output_file=args.output))
