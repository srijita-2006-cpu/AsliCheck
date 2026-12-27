import math
import re


COMMUNICATION_FLAGS = {
    "pressure": (
        "The seller is pressuring you to decide or pay quickly.",
        "Could you allow time for me to review the product and payment terms "
        "before deciding?",
    ),
    "off_platform": (
        "The seller is asking to continue or pay outside the retailer's "
        "platform.",
        "Can we keep communication and payment on the retailer's platform?",
    ),
    "contradictions": (
        "The seller's statements appear inconsistent with the listing.",
        "Could you clarify the difference between your message and the "
        "product listing?",
    ),
    "guarantees": (
        "The seller is making claims that may be difficult to verify.",
        "Could you point me to documentation or retailer information that "
        "supports this claim?",
    ),
}


def parse_price(value):
    if not isinstance(value, str):
        value = str(value or "")
    normalized = value.replace(",", "")
    if re.search(r"-\s*\d", normalized):
        return None
    cleaned = re.sub(r"[^0-9.]", "", normalized)
    if cleaned.count(".") > 1 or cleaned == "":
        return None
    try:
        amount = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(amount) or amount < 0:
        return None
    return amount


def summarize_rating_signal(rating, rating_count):
    rating_value = None
    if isinstance(rating, (int, float)) and not isinstance(rating, bool):
        if math.isfinite(rating) and 0 <= rating <= 5:
            rating_value = float(rating)
    elif isinstance(rating, str):
        rating_match = re.fullmatch(
            r"\s*([0-5](?:\.\d+)?)\s*(?:/5)?\s*",
            rating,
        )
        if rating_match is not None:
            parsed_rating = float(rating_match.group(1))
            if math.isfinite(parsed_rating) and 0 <= parsed_rating <= 5:
                rating_value = parsed_rating

    count_value = None
    if isinstance(rating_count, int) and not isinstance(rating_count, bool):
        if rating_count >= 0:
            count_value = rating_count
    elif isinstance(rating_count, str):
        count_text = rating_count.strip()
        if re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)", count_text):
            count_value = int(count_text.replace(",", ""))

    if rating_value is None and count_value is None:
        return (
            "The lookup did not return usable rating data, so there is no "
            "customer-rating signal to summarize. It cannot determine "
            "authenticity."
        )
    if rating_value is None:
        return (
            "The listing reports "
            + format(count_value, ",")
            + " ratings but no usable average score. The count alone does "
            "not show whether customer feedback is positive or negative, "
            "and it cannot determine authenticity."
        )

    rating_text = format(rating_value, ".1f")
    if count_value is None:
        return (
            "The reported average is "
            + rating_text
            + "/5, but the number of ratings is unavailable, so the strength "
            "of this customer-feedback signal is unclear. It does not verify "
            "authenticity."
        )
    if count_value < 20:
        return (
            "The average is "
            + rating_text
            + "/5 from "
            + format(count_value, ",")
            + " ratings, a small feedback sample. Treat it as a weak customer-"
            "satisfaction signal, not evidence of authenticity."
        )
    if rating_value < 3:
        return (
            "The low average of "
            + rating_text
            + "/5 across "
            + format(count_value, ",")
            + " ratings may signal customer-satisfaction concerns. Check "
            "recent low-star reviews for recurring issues; this is not proof "
            "the item is counterfeit."
        )
    if rating_value < 4:
        return (
            "The average of "
            + rating_text
            + "/5 across "
            + format(count_value, ",")
            + " ratings is mixed. Review recent low-star feedback for "
            "recurring concerns; ratings cannot verify authenticity."
        )
    if rating_value >= 4.3 and count_value >= 100:
        return (
            "The favorable average of "
            + rating_text
            + "/5 across "
            + format(count_value, ",")
            + " ratings is a positive customer-satisfaction signal. It does "
            "not prove the item or seller is authentic, or that reviews are "
            "genuine."
        )
    return (
        "The average of "
        + rating_text
        + "/5 across "
        + format(count_value, ",")
        + " ratings is a limited customer-feedback signal. It does not verify "
        "the seller or product's authenticity."
    )


def build_assessment_summary(assessment):
    seller = assessment.get("seller", {})
    product = assessment.get("product", {})
    product_checks = assessment.get("product_checks", {})
    purchase = assessment.get("purchase", {})

    warnings = []
    positives = []
    missing = []
    questions = []
    critical_concerns = []

    def check(field, positive, warning, question, critical=False):
        answer = field.get("answer", "not_sure")
        if answer == "yes":
            positives.append(positive)
        elif answer == "no":
            warnings.append(warning)
            questions.append(question)
            if critical:
                critical_concerns.append(warning)
        else:
            missing.append(warning)
            questions.append(question)

    check(
        {"answer": seller.get("identity_clear", "not_sure")},
        "A seller or business name is provided.",
        "The seller identity is unclear or not provided.",
        "Could you share the business or seller name responsible for this sale?",
        critical=True,
    )
    check(
        {"answer": seller.get("business_details", "not_sure")},
        "Business details are available to review.",
        "Business details are missing or unclear.",
        "Could you provide an official business website or other verifiable "
        "business details?",
    )
    check(
        {"answer": seller.get("contact_visible", "not_sure")},
        "A seller contact channel is shown.",
        "Seller contact information is missing or unclear.",
        "What is the retailer-approved way to contact you about this order?",
    )
    check(
        {"answer": seller.get("invoice_available", "not_sure")},
        "An invoice is offered or its availability is stated.",
        "Invoice availability is unclear.",
        "Can you provide a proper invoice showing the seller, item, and "
        "purchase details?",
    )
    check(
        {"answer": seller.get("authenticity_evidence", "not_sure")},
        "The seller says supporting authenticity or sourcing evidence is "
        "available; it has not been independently checked.",
        "Authenticity or sourcing evidence is not available or has not been "
        "confirmed.",
        "Could you share any available documentation about the product's "
        "source or authorized distribution? Please do not send sensitive "
        "personal or payment information.",
    )

    for flag in seller.get("communication_flags", []):
        flag_detail = COMMUNICATION_FLAGS.get(flag)
        if flag_detail is None:
            continue
        warning, question = flag_detail
        warnings.append(warning)
        questions.append(question)
        if flag == "off_platform":
            critical_concerns.append(warning)

    current_price = parse_price(product.get("current_price"))
    usual_price = parse_price(product.get("usual_price"))
    price_comparison = None
    if current_price is not None and usual_price is not None and usual_price > 0:
        discount_percent = max(
            0.0,
            ((usual_price - current_price) / usual_price) * 100,
        )
        price_comparison = {
            "current_price": current_price,
            "usual_price": usual_price,
            "discount_percent": round(discount_percent, 1),
        }
        if current_price <= usual_price * 0.6:
            warning = (
                "The price is at least 40% below the usual price you entered; "
                "the comparison source has not been verified."
            )
            warnings.append(warning)
            questions.append(
                "Could you confirm why the price is substantially below the "
                "usual price and whether conditions apply?"
            )
    elif product.get("current_price") and not product.get("usual_price"):
        missing.append(
            "There is no usual-price comparison from another source."
        )
        questions.append(
            "Is this the final price, and are there extra conditions or fees?"
        )

    check(
        {"answer": product_checks.get("specifications_complete", "not_sure")},
        "The product specifications appear complete based on your review.",
        "Important product specifications are missing or unclear.",
        "Could you confirm the exact model and full specifications, including "
        "what is included?",
    )
    check(
        {"answer": product_checks.get("images_consistent", "not_sure")},
        "The listing images appear consistent with the description based on "
        "your review.",
        "The listing images may not match the description or exact item.",
        "Could you confirm that the photos show the exact model and item that "
        "will be shipped?",
    )
    check(
        {"answer": product_checks.get("description_specific", "not_sure")},
        "The product description is specific enough to review.",
        "The product description is vague or lacks important details.",
        "Could you clarify the product's model, condition, included items, "
        "and any limitations?",
    )

    check(
        {"answer": purchase.get("payment_protected", "not_sure")},
        "A retailer-protected payment method is available according to your "
        "answers.",
        "Payment protection is not clear or is unavailable.",
        "Which payment options are covered by the retailer's buyer "
        "protection?",
        critical=True,
    )
    advance_payment = purchase.get("advance_payment", "not_sure")
    if advance_payment == "yes":
        warning = "Advance payment is requested."
        warnings.append(warning)
        questions.append(
            "Is advance payment required, and can it be made through the "
            "retailer's protected checkout?"
        )
    elif advance_payment == "not_sure":
        missing.append("Whether advance payment is required is unclear.")
        questions.append(
            "Is any advance payment required before the order is placed?"
        )

    check(
        {"answer": purchase.get("cod_available", "not_sure")},
        "Cash on delivery is available according to your answers.",
        "Cash on delivery is not available.",
        "Is cash on delivery available, and what inspection or payment "
        "conditions apply?",
    )
    check(
        {"answer": purchase.get("delivery_charges_clear", "not_sure")},
        "Delivery charges are stated.",
        "Delivery charges or extra fees are unclear.",
        "What is the total delivered price, including all fees?",
    )
    check(
        {"answer": purchase.get("tracking_available", "not_sure")},
        "Shipment tracking is available according to your answers.",
        "Tracking availability is unclear or unavailable.",
        "Which courier will deliver the order, and how will tracking be "
        "provided?",
    )
    check(
        {"answer": purchase.get("inspect_before_acceptance", "not_sure")},
        "The delivery terms allow inspection before acceptance, according to "
        "your answers.",
        "It is unclear whether the parcel can be inspected before acceptance.",
        "Can I inspect the parcel before accepting or paying the courier?",
    )
    check(
        {"answer": purchase.get("returns_clear", "not_sure")},
        "Return and refund terms are stated.",
        "Return or refund terms are unclear or missing.",
        "What are the written return, replacement, and refund terms for this "
        "item?",
    )

    if not positives:
        positives.append(
            "No positive checks were confirmed from the information entered."
        )

    if critical_concerns:
        recommendation = "Avoid for Now"
        risk_level = "High concern"
        recommendation_reason = (
            "Resolve the payment or seller-contact concerns before proceeding. "
            "These are warning signals, not proof of fraud or counterfeiting."
        )
    elif warnings or missing:
        recommendation = "Proceed with Caution"
        risk_level = "Needs more checking"
        recommendation_reason = (
            "Some concerns or unanswered checks remain. Verify them through "
            "the retailer or manufacturer before deciding."
        )
    else:
        recommendation = "Proceed"
        risk_level = "No concerns reported"
        recommendation_reason = (
            "No concerns were reported in these checks. This is not a safety, "
            "seller, or authenticity verification."
        )

    next_steps = []
    if any("seller" in item.casefold() or "business" in item.casefold() for item in warnings + missing):
        next_steps.append(
            "Review the seller's profile and contact them only through the "
            "retailer's official channel."
        )
    if any(
        term in item.casefold()
        for item in warnings + missing
        for term in ("specification", "image", "description", "price", "authenticity")
    ):
        next_steps.append(
            "Compare the exact model, specifications, photos, and price with "
            "the manufacturer's or a reputable retailer's information."
        )
    if any(
        term in item.casefold()
        for item in warnings + missing
        for term in ("payment", "advance", "delivery", "tracking", "parcel", "return")
    ):
        next_steps.append(
            "Check written payment, shipping, inspection, return, and refund "
            "terms before paying."
        )
    next_steps.append(
        "Keep the listing, order confirmation, seller messages, and parcel "
        "photos in case you need to contact the retailer."
    )

    unique_questions = []
    for question in questions:
        if question not in unique_questions:
            unique_questions.append(question)
    if unique_questions:
        message = (
            "Hello, I'm considering this product and would appreciate a few "
            "details before deciding:\n\n"
            + "\n".join("- " + question for question in unique_questions)
            + "\n\nThank you."
        )
    else:
        message = (
            "Hello, I'm considering this product. Could you please confirm "
            "the exact model, total price, payment protection, delivery, and "
            "return terms? Thank you."
        )

    return {
        "recommendation": recommendation,
        "risk_level": risk_level,
        "recommendation_reason": recommendation_reason,
        "positive_signs": positives,
        "warning_signs": warnings,
        "missing_information": missing,
        "next_steps": next_steps,
        "questions": unique_questions,
        "seller_message": message,
        "price_comparison": price_comparison,
    }
