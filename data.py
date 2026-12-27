# All listings, labels, sellers, and complaints in this file are made up.
import random


# Use a fixed seed so the random sample is repeatable.
random.seed(42)


# Keep the supported product categories in one place.
categories = [
    "chargers",
    "earphones",
    "power banks",
    "skincare",
    "cosmetics",
    "clothing",
    "shoes",
    "bags",
    "watches",
    "medicines",
    "toys",
    "food",
]


# Give each category sensible example product names.
category_products = {
    "chargers": ["20W Charger", "USB-C Charger", "Travel Charger"],
    "earphones": ["Wireless Earphones", "Wired Earphones", "Studio Earbuds"],
    "power banks": ["10000mAh Power Bank", "Slim Power Bank", "Travel Power Bank"],
    "skincare": ["Face Moisturizer", "Gentle Cleanser", "Daily Sunscreen"],
    "cosmetics": ["Matte Lip Color", "Soft Glow Powder", "Eye Color Palette"],
    "clothing": ["Cotton T-shirt", "Everyday Kurta", "Lightweight Jacket"],
    "shoes": ["Walking Shoes", "Canvas Sneakers", "Everyday Sandals"],
    "bags": ["Daily Backpack", "Canvas Tote", "Travel Sling Bag"],
    "watches": ["Classic Wristwatch", "Digital Watch", "Everyday Watch"],
    "medicines": ["Herbal Balm", "Vitamin Tablets", "Cooling Gel"],
    "toys": ["Wooden Building Set", "Soft Toy Bear", "Learning Blocks"],
    "food": ["Roasted Snack Mix", "Fruit Preserve", "Spiced Tea"],
}


# Keep the generated product prices within category-specific ranges.
price_ranges = {
    "chargers": (299, 2499),
    "earphones": (199, 4999),
    "power banks": (499, 3999),
    "skincare": (149, 1999),
    "cosmetics": (99, 2499),
    "clothing": (299, 4999),
    "shoes": (499, 7999),
    "bags": (299, 9999),
    "watches": (499, 14999),
    "medicines": (49, 999),
    "toys": (99, 3999),
    "food": (49, 999),
}


# Use fictional names throughout the sample listings.
brands = [
    "Arova",
    "Nivora",
    "Kivana",
    "Solvani",
    "Mirello",
    "Tavira",
    "Orvella",
    "Lumeno",
]


# Use fictional seller names throughout the sample listings.
sellers = [
    "Blue Kite Retail",
    "Maple Cart",
    "Silver Fern Store",
    "Bright Basket",
    "Northstar Goods",
    "Cedar Lane Shop",
    "Pebble Market",
    "Amber Square",
]


# Define choices shared by the generated listings and complaints.
return_policies = ["clear", "unclear", "none"]
yes_no_choices = ["yes", "no"]
seller_rating_values = [2.8, 3.2, 3.7, 4.0, 4.3, 4.6, 4.9]
product_rating_values = [2.5, 3.0, 3.4, 3.8, 4.1, 4.4, 4.7, 4.9]
price_factors = [0.45, 0.6, 0.75, 0.9, 1.0, 1.1]
complaint_issues = [
    "Product differed from listing",
    "Packaging looked unusual",
    "Batch code was unclear",
    "Item stopped working",
    "Possible quality concern",
]
complaint_evidence = [
    "Invoice",
    "Product photos",
    "Unboxing video",
    "Invoice and product photos",
]
seller_responses = [
    "Seller shared a clarification.",
    "Seller did not respond.",
    "Seller offered a return.",
    "Seller disputed the report.",
]
complaint_statuses = ["reviewed", "pending", "rejected"]


# Generate 500 random demo listings with overlapping feature values.
listings = []
listing_number = 1

while listing_number <= 500:
    category = random.choice(categories)
    brand = random.choice(brands)
    product_type = random.choice(category_products[category])
    product_name = brand + " " + product_type
    price_range = price_ranges[category]
    usual_price = round(random.uniform(price_range[0], price_range[1]), 2)
    price_factor = random.choice(price_factors)
    price = round(usual_price * price_factor, 2)
    label_number = random.randint(1, 4)

    if label_number == 1:
        simulated_label = "counterfeit"
    else:
        simulated_label = "genuine"

    seller_rating = random.choice(seller_rating_values)
    missing_seller_rating = random.randint(1, 20)
    if missing_seller_rating == 1:
        seller_rating = None

    batch_code = "B" + str(random.randint(20, 26)) + "-"
    batch_code = batch_code + str(random.randint(1000, 9999))
    missing_batch_code = random.randint(1, 15)
    if missing_batch_code == 1:
        batch_code = None

    listing = {
        "listing_id": "L" + str(listing_number).zfill(4),
        "link": "demo.shop/item-" + str(listing_number).zfill(4),
        "category": category,
        "brand": brand,
        "product_name": product_name,
        "price": price,
        "usual_price": usual_price,
        "seller_name": random.choice(sellers),
        "seller_age_days": random.randint(5, 4000),
        "seller_rating": seller_rating,
        "rating_count": random.randint(0, 2500),
        "product_rating": random.choice(product_rating_values),
        "return_policy": random.choice(return_policies),
        "contact_complete": random.choice(yes_no_choices),
        "photos_reused": random.choice(yes_no_choices),
        "description_spelling_errors": random.randint(0, 5),
        "batch_code": batch_code,
        "simulated_label": simulated_label,
    }
    listings.append(listing)
    listing_number = listing_number + 1


# Keep the fixed cases separate from the 500 generated listings.
demo_listings = [
    {
        "listing_id": "DEMO-CHARGER-A",
        "link": "demo.shop/charger-a",
        "category": "chargers",
        "brand": "VoltMax",
        "product_name": "VoltMax 20W Charger",
        "price": 799,
        "usual_price": 1999,
        "seller_name": "Harbor Point Electronics",
        "seller_age_days": 1095,
        "seller_rating": 4.5,
        "rating_count": 386,
        "product_rating": 4.3,
        "return_policy": "clear",
        "contact_complete": "yes",
        "photos_reused": "yes",
        "description_spelling_errors": 1,
        "batch_code": "B24-0731",
        "simulated_label": "counterfeit",
    },
    {
        "listing_id": "DEMO-CHARGER-B",
        "link": "demo.shop/charger-b",
        "category": "chargers",
        "brand": "VoltMax",
        "product_name": "VoltMax 20W Charger",
        "price": 899,
        "usual_price": 1999,
        "seller_name": "Meadowline Devices",
        "seller_age_days": 820,
        "seller_rating": 4.6,
        "rating_count": 219,
        "product_rating": 4.3,
        "return_policy": "clear",
        "contact_complete": "yes",
        "photos_reused": "no",
        "description_spelling_errors": 0,
        "batch_code": "B25-1842",
        "simulated_label": "genuine",
    },
    {
        "listing_id": "DEMO-EARBUDS",
        "link": "demo.shop/earbuds",
        "category": "earphones",
        "brand": "Nivora",
        "product_name": "Nivora Wireless Earbuds",
        "price": 999,
        "usual_price": 2499,
        "seller_name": "Bright Basket",
        "seller_age_days": 42,
        "seller_rating": 3.4,
        "rating_count": 61,
        "product_rating": 3.8,
        "return_policy": "unclear",
        "contact_complete": "no",
        "photos_reused": "yes",
        "description_spelling_errors": 2,
        "batch_code": None,
        "simulated_label": "counterfeit",
    },
    {
        "listing_id": "DEMO-POWER-BANK",
        "link": "demo.shop/power-bank",
        "category": "power banks",
        "brand": "Orvella",
        "product_name": "Orvella 10000mAh Power Bank",
        "price": 799,
        "usual_price": 1799,
        "seller_name": "Maple Cart",
        "seller_age_days": 680,
        "seller_rating": 4.1,
        "rating_count": 152,
        "product_rating": 4.2,
        "return_policy": "clear",
        "contact_complete": "yes",
        "photos_reused": "no",
        "description_spelling_errors": 0,
        "batch_code": "B25-5910",
        "simulated_label": "genuine",
    },
    {
        "listing_id": "DEMO-SUNSCREEN",
        "link": "demo.shop/sunscreen",
        "category": "skincare",
        "brand": "Solvani",
        "product_name": "Solvani Daily Sunscreen SPF 50",
        "price": 399,
        "usual_price": 699,
        "seller_name": "Silver Fern Store",
        "seller_age_days": 1200,
        "seller_rating": 4.6,
        "rating_count": 482,
        "product_rating": 4.4,
        "return_policy": "clear",
        "contact_complete": "yes",
        "photos_reused": "no",
        "description_spelling_errors": 0,
        "batch_code": "B26-2104",
        "simulated_label": "genuine",
    },
]


# Add some complaints to random listings, independent of their labels.
complaints = []
complaint_number = 1

for listing in listings:
    should_add_complaint = random.randint(1, 5)
    if should_add_complaint == 1:
        complaint_count = random.randint(1, 2)
        complaint_index = 1
        while complaint_index <= complaint_count:
            complaint_month = random.randint(1, 12)
            complaint_day = random.randint(1, 28)
            complaint_date = "2026-" + str(complaint_month).zfill(2) + "-"
            complaint_date = complaint_date + str(complaint_day).zfill(2)
            complaint = {
                "complaint_id": "C" + str(complaint_number).zfill(4),
                "listing_id": listing["listing_id"],
                "date": complaint_date,
                "issue": random.choice(complaint_issues),
                "description": "Buyer reported an issue after checking the item.",
                "evidence": random.choice(complaint_evidence),
                "seller_response": random.choice(seller_responses),
                "status": random.choice(complaint_statuses),
            }
            complaints.append(complaint)
            complaint_number = complaint_number + 1
            complaint_index = complaint_index + 1


# Ensure at least one genuine random listing has a rejected complaint.
genuine_listing_id = None
for listing in listings:
    if listing["simulated_label"] == "genuine":
        genuine_listing_id = listing["listing_id"]
        break

rejected_complaint = {
    "complaint_id": "C" + str(complaint_number).zfill(4),
    "listing_id": genuine_listing_id,
    "date": "2026-06-15",
    "issue": "Possible quality concern",
    "description": "A complaint was rejected after review.",
    "evidence": "Product photos",
    "seller_response": "Seller disputed the report.",
    "status": "rejected",
}
complaints.append(rejected_complaint)
complaint_number = complaint_number + 1


# Add exactly three reviewed complaints to the first fixed demo case.
demo_a_complaints = [
    {
        "complaint_id": "DEMO-C1",
        "listing_id": "DEMO-CHARGER-A",
        "date": "2026-02-14",
        "issue": "Overheated",
        "description": "Buyer reported that the charger became unusually hot.",
        "evidence": "Invoice + unboxing video",
        "seller_response": "Seller said the item was checked before dispatch.",
        "status": "reviewed",
    },
    {
        "complaint_id": "DEMO-C2",
        "listing_id": "DEMO-CHARGER-A",
        "date": "2026-04-03",
        "issue": "Blurry batch code",
        "description": "Buyer reported that the batch code photo was unclear.",
        "evidence": "Invoice + unboxing video",
        "seller_response": "Seller shared a clearer packaging photo.",
        "status": "reviewed",
    },
    {
        "complaint_id": "DEMO-C3",
        "listing_id": "DEMO-CHARGER-A",
        "date": "2026-07-22",
        "issue": "Different pack",
        "description": "Buyer reported that the received pack differed from the listing.",
        "evidence": "Invoice + unboxing video",
        "seller_response": "Seller said packaging can vary by batch.",
        "status": "reviewed",
    },
]

for complaint in demo_a_complaints:
    complaints.append(complaint)

demo_sample_complaints = [
    {
        "complaint_id": "DEMO-EARBUDS-C1",
        "listing_id": "DEMO-EARBUDS",
        "date": "2026-05-12",
        "issue": "Item differed from listing",
        "description": "Buyer reported that the earbuds did not match the listing photos.",
        "evidence": "Product photos",
        "seller_response": "Seller offered a return.",
        "status": "reviewed",
    },
    {
        "complaint_id": "DEMO-POWER-BANK-C1",
        "listing_id": "DEMO-POWER-BANK",
        "date": "2026-03-08",
        "issue": "Capacity label concern",
        "description": "Buyer reported that the package capacity label was unclear.",
        "evidence": "Product photos",
        "seller_response": "Seller shared a packaging photo.",
        "status": "reviewed",
    },
    {
        "complaint_id": "DEMO-SUNSCREEN-C1",
        "listing_id": "DEMO-SUNSCREEN",
        "date": "2026-07-01",
        "issue": "Packaging looked different",
        "description": "Buyer reported that the received package differed from the listing.",
        "evidence": "Invoice and product photos",
        "seller_response": "Seller said packaging can vary by batch.",
        "status": "reviewed",
    },
]

for complaint in demo_sample_complaints:
    complaints.append(complaint)


# Find a listing by its demo link, including the fixed sample cases.
def find_listing(link):
    for listing in listings:
        if listing["link"] == link:
            return listing

    for listing in demo_listings:
        if listing["link"] == link:
            return listing

    return None


# Return only complaints that passed the demo review status.
def get_reviewed_complaints(listing_id):
    reviewed_complaints = []
    for complaint in complaints:
        if complaint["listing_id"] == listing_id:
            if complaint["status"] == "reviewed":
                reviewed_complaints.append(complaint)

    return reviewed_complaints


# Print category and label totals when this file runs as a script.
def print_counts():
    category_counts = {}
    label_counts = {}

    for category in categories:
        category_counts[category] = 0

    label_counts["genuine"] = 0
    label_counts["counterfeit"] = 0

    all_listings = []
    for listing in listings:
        all_listings.append(listing)
    for listing in demo_listings:
        all_listings.append(listing)

    for listing in all_listings:
        category = listing["category"]
        label = listing["simulated_label"]
        category_counts[category] = category_counts[category] + 1
        label_counts[label] = label_counts[label] + 1

    print("Random listings:", len(listings))
    print("Fixed demo listings:", len(demo_listings))
    print("Total listings:", len(all_listings))
    print("Counts per category:")
    for category in categories:
        print(category + ":", category_counts[category])

    print("Counts per simulated label:")
    print("genuine:", label_counts["genuine"])
    print("counterfeit:", label_counts["counterfeit"])


if __name__ == "__main__":
    print_counts()
