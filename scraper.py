import os
import json
import logging
import requests
import time
from playwright.sync_api import sync_playwright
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
PRODUCT_LIST_URL = "https://chadsflooring.bz/products" # Assuming this is the main product page

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- Helper Functions ---

def track_analytics_event(event_name, event_data=None):
    """
    Track analytics events via Vercel Web Analytics API.
    This helps monitor scraper performance and success rates.
    
    Args:
        event_name (str): Name of the event to track
        event_data (dict): Optional additional data to include
    """
    try:
        # Vercel Web Analytics endpoint
        analytics_url = "https://api.vercel.com/analytics"
        
        payload = {
            "event": event_name,
            "timestamp": int(time.time() * 1000),
            "properties": event_data or {}
        }
        
        # Note: In production, you might want to use VERCEL_ANALYTICS_ID from env
        # For now, we'll log this locally and let Vercel's analytics capture via script tag
        logging.info(f"Analytics event: {event_name} - {event_data}")
        
    except Exception as e:
        logging.warning(f"Failed to track analytics event: {e}")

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
        response = requests.post(url, data=payload)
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
    """Performs the login and scraping operation using Playwright."""
    if not USERNAME or not PASSWORD:
        logging.error("USERNAME or PASSWORD not set.")
        return []

    products = []
    
    # Vercel environment requires the Playwright browser to be installed
    # The @vercel/python builder handles the installation of the browser binary
    with sync_playwright() as p:
        # Use chromium as it's generally well-supported
        browser = p.chromium.launch()
        page = browser.new_page()
        
        try:
            logging.info(f"Navigating to login page: {LOGIN_URL}")
            page.goto(LOGIN_URL)
            
            # 1. Login
            logging.info("Attempting to log in...")
            page.fill('input[name="username"]', USERNAME)
            page.fill('input[name="password"]', PASSWORD)
            page.click('button[type="submit"]')
            
            # Wait for navigation after login. Adjust selector as needed.
            page.wait_for_url(PRODUCT_LIST_URL, timeout=10000)
            logging.info("Login successful. Navigating to product page.")
            
            # 2. Scrape Product List
            page.goto(PRODUCT_LIST_URL)
            page.wait_for_selector(".product-card", timeout=15000) # Assuming a class for product cards
            
            product_elements = page.locator(".product-card").all()
            logging.info(f"Found {len(product_elements)} product elements.")
            
            for element in product_elements:
                try:
                    # Extract data from each product card
                    name = element.locator(".product-name").inner_text()
                    brand = element.locator(".product-brand").inner_text()
                    price_text = element.locator(".product-price").inner_text()
                    stock_text = element.locator(".product-stock").inner_text()
                    url = page.url # Or element.locator("a").get_attribute("href") if available
                    
                    # Clean and convert data
                    price = float(re.sub(r'[^\d.]', '', price_text))
                    stock = int(re.sub(r'[^\d]', '', stock_text))
                    
                    products.append({
                        "name": name.strip(),
                        "brand": brand.strip(),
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
            
        finally:
            browser.close()
            
    return products

# --- Main Vercel Handler ---

def handler(request, response):
    """
    The main entry point for the Vercel serverless function.
    This function is executed when the /scraper route is hit (e.g., by Vercel Cron).
    """
    logging.info("Scraper function started.")
    
    # Track the scraping attempt
    track_analytics_event("scraper_started", {"timestamp": int(time.time())})
    
    try:
        # 1. Perform scraping
        scraped_products = scrape_products()
        
        # Track successful scrape
        track_analytics_event("scraper_completed", {
            "products_count": len(scraped_products),
            "success": True
        })
        
        # 2. Format and send results to Telegram
        message = format_product_message(scraped_products)
        send_telegram_message(message)
        
        # Track notification sent
        track_analytics_event("notification_sent", {
            "products_count": len(scraped_products)
        })
        
        # 3. Return a response for Vercel
        response.status = 200
        response.content_type = "application/json"
        response.send(json.dumps({
            "status": "success",
            "message": "Scraping and Telegram notification complete.",
            "products_count": len(scraped_products)
        }))
    except Exception as e:
        # Track error
        track_analytics_event("scraper_error", {
            "error": str(e),
            "success": False
        })
        
        # Return error response
        response.status = 500
        response.content_type = "application/json"
        response.send(json.dumps({
            "status": "error",
            "message": f"Scraping failed: {str(e)}"
        }))

# This is a common pattern for Vercel Python serverless functions
# The actual execution environment might call a different entry point,
# but for the simple vercel.json provided, this structure is robust.
# We will use a simple execution block for the provided vercel.json structure.
if __name__ == "__main__":
    # This block is for local testing or if Vercel executes the script directly
    # without a request/response object.
    
    # For Vercel Cron, the request will hit the /scraper route, and the
    # @vercel/python builder will handle the execution.
    
    # Since we cannot fully replicate the Vercel environment, we will assume
    # the script is executed and the main logic runs.
    
    # The provided vercel.json is simple, so we'll just run the core logic.
    
    track_analytics_event("scraper_started", {"timestamp": int(time.time())})
    
    try:
        scraped_products = scrape_products()
        
        track_analytics_event("scraper_completed", {
            "products_count": len(scraped_products),
            "success": True
        })
        
        message = format_product_message(scraped_products)
        send_telegram_message(message)
        
        track_analytics_event("notification_sent", {
            "products_count": len(scraped_products)
        })
        
        print(json.dumps({
            "status": "success",
            "message": "Scraping and Telegram notification complete.",
            "products_count": len(scraped_products)
        }))
    except Exception as e:
        track_analytics_event("scraper_error", {
            "error": str(e),
            "success": False
        })
        
        print(json.dumps({
            "status": "error",
            "message": f"Scraping failed: {str(e)}"
        }))
