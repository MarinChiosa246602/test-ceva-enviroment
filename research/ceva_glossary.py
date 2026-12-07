"""Dutch -> English word list for the CEVA data (labels only, no free text).

Use it from a script in research/ (this file sits there) or from a research notebook
(research/README.md says how):
    from ceva_glossary import add_english_columns, labels_to_english
    tickets = add_english_columns(tickets)
    print(labels_to_english(text.loc[0, "request"]))

It translates the fixed words: categories, subcategories, statuses, closure codes and the
labels of the bol form. Free text (the problem description, the messages) stays Dutch:
translating that needs a translation model, which needs CEVA's approval first.
"""

import re

import pandas as pd

CATEGORY = {
    "1. Voorraadcheck": "1. Stock check",
    "2. Receiving": "2. Receiving",
    "3. Dimensiescanner": "3. Dimension scanner (re-measurement)",
    "4. Outbound": "4. Outbound",
    "5. Retouren": "5. Returns",
    "6. Algemeen": "6. General",
    "Expeditie IN": "Inbound expedition (old category)",
}

SUBCATEGORY = {
    "1.1 Informatievoorziening": "1.1 Information request",
    "1.2 Voorraad gecorrigeerd": "1.2 Stock corrected",
    "2.1 Geen van de missende": "2.1 None of the missing items found",
    "2.2 Deel van de missende": "2.2 Part of the missing items found",
    "2.3 Alle missende items gevond": "2.3 All missing items found",
    "2.4 Overig": "2.4 Other",
    "3.1 Hermetingsverzoek": "3.1 Re-measurement request",
    "4.1 Informatievoorziening": "4.1 Information request",
    "5.1 NCO/URO": "5.1 NCO/URO (return codes)",
    "5.2 Overig": "5.2 Other",
    "6.1 Informatievoorziening": "6.1 Information request",
    "Cadeaubonnen": "Gift cards",
    "Correctie verzoek": "Correction request",
    "DHL": "DHL",
    "Diverse vragen bol.": "Various questions from bol",
    "Fraudeverdenking": "Suspected fraud",
    "Hermetingsverzoek": "Re-measurement request",
    "Informatievoorziening": "Information request",
    "Interne vragen": "Internal questions",
    "Missende items": "Missing items",
    "NCO": "NCO (return code)",
    "Ombundelverzoek": "Re-bundling request",
    "Omstickerverzoek": "Re-labelling request",
    "Owner omzetten": "Change owner",
    "Rode kaart": "Red card",
    "Rode/gele kaart": "Red/yellow card",
    "Surplus": "Surplus",
    "URO": "URO (return code)",
}

STATUS = {
    "Actie vereist": "Action required",
    "Afgemeld": "Closed (final)",
    "Gereed gemeld": "Completed",
    "In behandeling": "In progress",
    "Nieuw": "New",
    "Reactie ontvangen": "Reply received",
    "Wacht op antwoord - bol.com": "Waiting for reply - bol.com",
    "Wacht op antwoord - intern": "Waiting for reply - internal (warehouse)",
}

DURATION = {
    "1 werkdag": "1 working day",
    "2 werkdagen": "2 working days",
    "5 werkdagen": "5 working days",
}

# Closure codes: the text after the number (old codes start with a number like "1.2.1")
CLOSURE = {
    "dubbele melding": "Duplicate report",
    "overig": "Other",
    "geen voorraad": "No stock",
    "voorraad ligt correct": "Stock is correct",
    "geen reactie, ticket gesloten": "No reply, ticket closed",
    "leverancier verkeerd gestickerd": "Supplier labelled wrongly",
    "inbound verkeerd gestickerd": "Labelled wrongly at inbound",
    "brc verkeerd gestickerd": "Labelled wrongly at BRC",
    "content website bol niet juist": "bol website content not correct",
    "content website bol. niet juist": "bol website content not correct",
    "put-away verkeerd aantal ingeboekt": "Wrong quantity booked at put-away",
    "omstickerverzoek": "Re-labelling request",
    "ombundelverzoek": "Re-bundling request",
    "omboeken vernietigen/opkoper/defect": "Rebook to destroy / buyer / defect",
    "omboeken vernietigen/defect": "Rebook to destroy / defect",
    "onverkoopbare voorraad": "Unsellable stock",
    "onverkoopbare voorraad/opkoper": "Unsellable stock / buyer",
    "minder geleverd dan voorgemeld": "Fewer delivered than announced",
    "stock niet conform pa/receiving": "Stock not matching pre-advice (pa) / receiving",
    "zending niet ontvangen": "Shipment not received",
    "levering retour nav rode kaart": "Delivery returned after a red card",
    "items lagen in stock": "Items were in stock",
    "items lagen bij exceptions": "Items were at exceptions",
    "ingeboekt verkeerde supplier/packlist": "Booked on the wrong supplier / packlist",
    "zending correct verwerkt": "Shipment processed correctly",
    "vervangende ean ontvangen": "Replacement EAN received",
    "ingeboekt vanuit wip": "Booked from WIP",
    "retour vanuit exceptions": "Returned from exceptions",
    "niet voorgemeld": "Not announced",
    "leverancier aanmaken": "Create supplier",
    "verificatie": "Verification",
    "ceva verkeerd verpakt": "Packed wrongly at CEVA",
    "dhl": "DHL",
    "niet ontvangen": "Not received",
    "transport": "Transport",
    "klantretour": "Customer return",
    "afmetingen verificatie": "Dimension check",
    "alles gevonden": "All found",
    "deel gevonden": "Part found",
    "niet gevonden": "Not found",
    "eigen kennis / ervaring": "Own knowledge / experience",
    "geen actie nodig": "No action needed",
    "geweigerd ticket": "Refused ticket",
    "inbound heeft een fout gemaakt": "Error at inbound",
    "informatie verstrekt": "Information provided",
    "klachten over leveranciers": "Complaints about suppliers",
    "retour naar leverancier": "Return to supplier",
    "rode/gele kaart": "Red/yellow card",
    "systeem correctie": "System correction",
    "verhuisd naar andere site": "Moved to another site",
    "verwerkt of op voorraad geplaatst": "Processed or put into stock",
}

# Labels of the bol form and of email headers, as they appear before a colon
LABELS = {
    "onderwerp": "Subject",
    "naar": "To",
    "datum verzonden": "Date sent",
    "van": "From",
    "aan": "To",
    "verzonden": "Sent",
    "locatie": "Location",
    "ean": "EAN",
    "ean/sku": "EAN/SKU",
    "type verzoek": "Request type",
    "openingstijden partnerservice": "Partner service opening hours",
    "ma-vrij": "Mon-Fri",
    "sellerid": "Seller ID",
    "seller id": "Seller ID",
    "missende aantal": "Missing quantity",
    "gevonden aantal": "Found quantity",
    "aantal besteld": "Quantity ordered",
    "aantal": "Quantity",
    "logpad": "Logistics route",
    "partnervraag": "Partner question",
    "het gaat om": "It concerns",
    "link scp": "SCP link",
    "scp link": "SCP link",
    "scp id": "SCP ID",
    "shipment id": "Shipment ID",
    "vraag/ beschrijving": "Question / description",
    "vraag/beschrijving": "Question / description",
    "voorraadlocatie": "Stock location",
    "vraag": "Question",
    "leverancier": "Supplier",
    "oorspronkelijke melding": "Original report",
    "probleembeschrijving": "Problem description",
    "probleembeschrijving/ te onderzoeken": "Problem description / to investigate",
    "te onderzoeken": "To investigate",
    "owner": "Owner",
    "reactie": "Reply",
    "extra informatie": "Extra information",
    "missende items": "Missing items",
    "ontvangen door de klant": "Received by the customer",
    "ontvangen door klant": "Received by the customer",
    "ons verzoek": "Our request",
    "reden van check": "Reason for the check",
    "de voorraad van ean": "The stock of EAN",
    "verkoopnummer": "Sales number",
    "warehouse order id": "Warehouse order ID",
    "bestelnummers": "Order numbers",
    "bestelnummer": "Order number",
    "ordernummer": "Order number",
    "productnaam": "Product name",
    "product naam": "Product name",
    "reden van omlabeling": "Reason for re-labelling",
    "oude bsku": "Old bSKU",
    "nieuwe bsku": "New bSKU",
    "verzoek": "Request",
    "eenheidsnummer": "Unit number",
    "zendingsnummer": "Shipment number",
    "klantnaam": "Customer name",
    "adresgegevens": "Address details",
    "aantal pallets": "Number of pallets",
    "aantal colli": "Number of parcels",
    "packlist": "Packlist",
    "warehouse": "Warehouse",
    "website": "Website",
    "case": "Case",
}


def closure_to_english(code):
    """'1.2.1 Leverancier verkeerd gestickerd' -> '1.2.1 Supplier labelled wrongly'."""
    if pd.isna(code):
        return code
    code = str(code).replace("\xa0", " ").strip()
    m = re.match(r"^(\d+(?:\.\d+)*)\s+(.*)$", code)
    number, words = (m.group(1) + " ", m.group(2)) if m else ("", code)
    return number + CLOSURE.get(words.lower(), words + " (not in list)")


def add_english_columns(df):
    """Add English columns next to the Dutch ones. The Dutch columns stay as they are."""
    df = df.copy()
    if "Category" in df:
        df["Category_en"] = df["Category"].map(CATEGORY).fillna(df["Category"])
    if "Subcategory" in df:
        df["Subcategory_en"] = df["Subcategory"].map(SUBCATEGORY).fillna(df["Subcategory"])
    if "Status" in df:
        df["Status_en"] = df["Status"].map(STATUS).fillna(df["Status"])
    if "Duration" in df:
        df["Duration_en"] = df["Duration"].map(DURATION).fillna(df["Duration"])
    if "Closure Code" in df:
        df["Closure_en"] = df["Closure Code"].map(closure_to_english)
    return df


_LABEL_LINE = re.compile(r"(?m)^([ \t*]*)([A-Za-z][A-Za-z /()&-]{2,40}?)([ \t*]*:)")


def labels_to_english(text):
    """Translate the labels at the start of a line ('Type verzoek:' -> 'Request type:'). The values stay."""

    def swap(m):
        english = LABELS.get(m.group(2).strip().lower())
        return f"{m.group(1)}{english}{m.group(3)}" if english else m.group(0)

    return _LABEL_LINE.sub(swap, text)
