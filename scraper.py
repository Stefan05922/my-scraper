import os
import re
import json
import logging
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

# Load environment variables from .env file (for local testing)
load_dotenv()

# --- Configuration ---
# Sensitive information is loaded from environment variables
USERNAME = os.environ.get("USERNAME")
PASSWORD = os.environ.get("PASSWORD")
BOT_TOKEN = os.environ.get("BOT_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

# Target URL
LOGIN_URL = "https://chadsflooring.bz/login"
PRODUCT_LIST_URL = "https://chadsflooring.bz/products"

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- Helper Functions ---

def send_telegram_message(message):
    """Sends a message to the specified Telegram chat."""
    if not BOT_TOKEN or not CHAT_ID:
        logging.error("Telegram BOT_TOKEN or CHAT_ID not set.")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "Markdown"
    }

    try:
        response = requests.post(url, data=payload, timeout=10)
        response.raise_for_status()
        logging.info("Telegram message sent successfully.")
        return True
    except requests.exceptions.RequestException as e:
        logging.error(f"Failed to send Telegram message: {e}")
        return False

def format_product_message(products):
    """Formats the list of products into a Markdown message for Telegram."""
    if not products:
        return "🚨 **Scraping Failed** or **No New Products Found**."

    message = "✨ **New Product Scrape Report** ✨\n\n"

    for product in products:
        message += f"*{product['name']}* ({product['brand']})\n"
        message += f"  - Price: ${product['price']:.2f}\n"
        message += f"  - Stock: {product['stock']}\n"
        message += f"  - URL: {product['url']}\n\n"

    message += f"Total products scraped: {len(products)}"
    return message

def scrape_products():
    """Performs the login and scraping operation using requests + BeautifulSoup."""
    if not USERNAME or not PASSWORD:
        logging.error("USERNAME or PASSWORD not set.")
        return []

    products = []

    # Create a session to persist cookies across requests
    session = requests.Session()
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    })

    try:
        # 1. Get login page to retrieve any CSRF tokens or form data
        logging.info(f"Navigating to login page: {LOGIN_URL}")
        login_page = session.get(LOGIN_URL, timeout=10)
        login_page.raise_for_status()

        # Parse login page to find CSRF token or other hidden fields
        soup = BeautifulSoup(login_page.content, 'html.parser')
        login_form = soup.find('form')

        # Build login payload
        login_data = {
            'username': USERNAME,
            'password': PASSWORD
        }

        # Include any hidden fields (like CSRF tokens)
        if login_form:
            for hidden in login_form.find_all('input', type='hidden'):
                if hidden.get('name') and hidden.get('value'):
                    login_data[hidden['name']] = hidden['value']

        # 2. Submit login form
        logging.info("Attempting to log in...")
        login_response = session.post(LOGIN_URL, data=login_data, timeout=10, allow_redirects=True)
        login_response.raise_for_status()

        # Check if login was successful (adjust based on actual site behavior)
        if 'login' in login_response.url.lower() and login_response.url != PRODUCT_LIST_URL:
            logging.error("Login failed - still on login page")
            return []

        logging.info("Login successful. Navigating to product page.")

        # 3. Scrape Product List
        products_page = session.get(PRODUCT_LIST_URL, timeout=10)
        products_page.raise_for_status()

        soup = BeautifulSoup(products_page.content, 'html.parser')
        product_cards = soup.find_all(class_='product-card')

        logging.info(f"Found {len(product_cards)} product elements.")

        for card in product_cards:
            try:
                # Extract data from each product card
                name_elem = card.find(class_='product-name')
                brand_elem = card.find(class_='product-brand')
                price_elem = card.find(class_='product-price')
                stock_elem = card.find(class_='product-stock')
                link_elem = card.find('a')

                if not all([name_elem, brand_elem, price_elem, stock_elem]):
                    continue

                name = name_elem.get_text(strip=True)
                brand = brand_elem.get_text(strip=True)
                price_text = price_elem.get_text(strip=True)
                stock_text = stock_elem.get_text(strip=True)

                # Get product URL
                url = PRODUCT_LIST_URL
                if link_elem and link_elem.get('href'):
                    href = link_elem['href']
                    if href.startswith('http'):
                        url = href
                    elif href.startswith('/'):
                        url = f"https://chadsflooring.bz{href}"
                    else:
                        url = f"https://chadsflooring.bz/{href}"

                # Clean and convert data
                price = float(re.sub(r'[^\d.]', '', price_text))
                stock = int(re.sub(r'[^\d]', '', stock_text))

                products.append({
                    "name": name,
                    "brand": brand,
                    "price": price,
                    "stock": stock,
                    "url": url
                })
            except Exception as e:
                logging.warning(f"Could not parse a product card: {e}")
                continue

    except Exception as e:
        logging.error(f"An error occurred during scraping: {e}")
        send_telegram_message(f"❌ **Scraping Error**\n\nAn error occurred during the scheduled scrape: {e}")

    return products

# --- Main Vercel Handler ---

def handler(request, response):
    """
    The main entry point for the Vercel serverless function.
    This function is executed when the /scraper route is hit (e.g., by Vercel Cron).
    """
    logging.info("Scraper function started.")

    # 1. Perform scraping
    scraped_products = scrape_products()

    # 2. Format and send results to Telegram
    message = format_product_message(scraped_products)
    send_telegram_message(message)

    # 3. Return a response for Vercel
    response.status = 200
    response.content_type = "application/json"
    response.send(json.dumps({
        "status": "success",
        "message": "Scraping and Telegram notification complete.",
        "products_count": len(scraped_products)
    }))

# For local testing or direct execution
if __name__ == "__main__":
    scraped_products = scrape_products()
    message = format_product_message(scraped_products)
    send_telegram_message(message)

    print(json.dumps({
        "status": "success",
        "message": "Scraping and Telegram notification complete.",
        "products_count": len(scraped_products)
    }))
