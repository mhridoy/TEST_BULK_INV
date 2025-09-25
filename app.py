import streamlit as st
import pandas as pd
from datetime import date
from jinja2 import Template
from num2words import num2words
import os
import base64
import io
import zipfile

# WeasyPrint availability check
def check_weasyprint():
    global WEASYPRINT_AVAILABLE, HTML
    try:
        from weasyprint import HTML as WeasyHTML
        HTML = WeasyHTML
        WEASYPRINT_AVAILABLE = True
        return True
    except ImportError as e:
        WEASYPRINT_AVAILABLE = False
        st.warning(f"⚠️ WeasyPrint not available: {e}")
        st.info("Will generate HTML files instead. Install system dependencies to enable PDF generation.")
        return False
    except Exception as e:
        WEASYPRINT_AVAILABLE = False
        st.warning(f"⚠️ WeasyPrint error: {e}")
        st.info("Will generate HTML files instead.")
        return False

WEASYPRINT_AVAILABLE = False
HTML = None

def format_bank_details(details):
    """
    Process each line of the provided bank details:
    Bold the text before a colon and join the lines with HTML <br>.
    """
    lines = details.splitlines()
    formatted_lines = []
    for line in lines:
        if ':' in line:
            parts = line.split(":", 1)
            heading = parts[0].strip()
            content = parts[1].strip()
            formatted_line = f"<strong>{heading}:</strong> {content}" if content else f"<strong>{heading}:</strong>"
            formatted_lines.append(formatted_line)
        else:
            formatted_lines.append(line)
    return "<br>".join(formatted_lines)

def get_company_data():
    """
    Retrieve company data from a Google Sheet via CSV export.
    The sheet must contain "Company Name" and "Company Address" columns.
    """
    sheet_id = "1tj__5HXGHKOgJBwtW8VhE0jeW4Us7h_OeO7rtNN4d64"  # Replace if needed
    sheet_name = "Sheet1"
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&sheet={sheet_name}"
    try:
        import ssl
        # Create SSL context that doesn't verify certificates
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE
        
        # Use requests if available, fallback to pandas with SSL context
        try:
            import requests
            response = requests.get(url, verify=False)
            response.raise_for_status()
            from io import StringIO
            df = pd.read_csv(StringIO(response.text), dtype=str).fillna("")
        except ImportError:
            # Fallback to pandas with SSL context - this may not work on all systems
            df = pd.read_csv(url, dtype=str).fillna("")
            
        df.columns = df.columns.str.strip()
        return df
    except Exception as e:
        st.warning(f"Could not fetch company data from Google Sheets: {e}")
        st.info("Using default company options. You can manually edit company info below.")
        # Return default company data
        return pd.DataFrame({
            'Company Name': ['TABIB AL ARABIA TRADING CO.', 'TABIB AL ARABIA FOR ENVIRONMENTAL SERVICES CO.'],
            'Company Address': ['RIYADH, SAUDI ARABIA', 'RIYADH, SAUDI ARABIA']
        })

def get_base64_encoded_image(image_path):
    """
    Convert an image file to base64 encoded string
    """
    try:
        with open(image_path, "rb") as img_file:
            return base64.b64encode(img_file.read()).decode('utf-8')
    except Exception as e:
        st.error(f"Error encoding image: {e}")
        return ""

def generate_invoice_pdf(company_info, customer_ref, invoice_number, invoice_date, bank_details, items, invoice_currency, sar_rate=None, seal_image_path="seal.png"):
    """
    Render the HTML invoice template and generate a PDF.

    • For both USD and SAR invoices:
      – Compute totals in USD and SAR from the items.
      – Convert USD total to words (using num2words with currency formatting).
      – For SAR, round to 3 decimals, split integer and fractional parts, and convert to words.
    """
    # Determine if any item uses LME features
    lme_used = any(item.get("lme_applied", False) for item in items)

    # Encode the seal image to base64
    seal_image_base64 = get_base64_encoded_image(seal_image_path)

    # Compute totals
    if invoice_currency == "USD":
        total_usd = sum(item['qty'] * item['rate'] for item in items)
        total_sar = total_usd * sar_rate if sar_rate else 0.0
    else:  # SAR invoice
        total_sar = sum(item['qty'] * item['rate'] for item in items)
        total_usd = total_sar / sar_rate if sar_rate else 0.0

    # USD amount in words
    raw_usd_words = num2words(total_usd, to='currency', lang='en')
    total_usd_words = raw_usd_words.replace("euro", "dollar").replace("Euros", "Dollars")
    total_usd_words = total_usd_words[0].upper() + total_usd_words[1:]

    # SAR amount in words
    total_sar_rounded = round(total_sar, 3)
    total_sar_str = "{:.2f}".format(total_sar_rounded)
    integer_part, decimal_part = total_sar_str.split(".")
    integer_words = num2words(int(integer_part), lang='en').capitalize()
    decimal_words = num2words(int(decimal_part), lang='en').lower()
    total_sar_words = f"{integer_words} point {decimal_words} Saudi Riyal"

    context = {
        "company_info": company_info,
        "customer_ref": customer_ref,
        "invoice_number": invoice_number,
        "invoice_date": invoice_date.strftime("%Y-%m-%d"),
        "sar_rate": sar_rate,
        "bank_details": format_bank_details(bank_details),
        "items": items,
        "total_usd": total_usd,
        "total_sar": total_sar,
        "total_usd_words": total_usd_words,
        "total_sar_words": total_sar_words,
        "lme_used": lme_used,
        "invoice_currency": invoice_currency,
        "seal_image_base64": seal_image_base64
    }

    template_path = "invoice_template.html"
    if not os.path.exists(template_path):
        st.error("Missing invoice_template.html. Make sure it is in the same folder as app.py.")
        return None

    with open(template_path, "r", encoding="utf-8") as file:
        template_content = file.read()

    template = Template(template_content)
    rendered_html = template.render(**context)
    pdf_file_path = "invoice.pdf"
    
    if WEASYPRINT_AVAILABLE:
        HTML(string=rendered_html).write_pdf(pdf_file_path)
        return pdf_file_path
    else:
        # Save as HTML if PDF generation is not available
        html_file_path = "invoice.html"
        with open(html_file_path, "w", encoding="utf-8") as f:
            f.write(rendered_html)
        return html_file_path

# --------------------- Streamlit Application --------------------- #

st.title("Invoice Generator")

# Check WeasyPrint availability at startup
weasyprint_success = check_weasyprint()
if weasyprint_success:
    st.success("✅ **PDF Generation**: Ready! PDFs will be generated.")
else:
    st.info("📄 **PDF Generation**: HTML files will be generated instead.")

# --- Select Invoice Type ---
invoice_currency = st.radio(
    "Choose Invoice Type",
    ("USD", "SAR"),
    index=0,
    key="invoice_type"
)

# --- SAR Rate Input ---
sar_rate_text = st.text_input("Dollar to SAR Rate", value="3.7475", key="sar_rate", help="Enter dollar to SAR exchange rate")
try:
    sar_rate = float(sar_rate_text) if sar_rate_text else 3.7475
except ValueError:
    st.error("Please enter a valid number for SAR rate")
    sar_rate = 3.7475

# --- Company Data Section ---
st.subheader("Select Company Info from Google Sheets")
company_data = get_company_data()
if company_data is not None:
    st.dataframe(company_data)
    if "Company Name" in company_data.columns and "Company Address" in company_data.columns:
        companies = company_data["Company Name"].tolist()
        if companies:
            selected_company = st.selectbox("Select a Company", options=companies, key="company_selectbox")
            try:
                company_address = company_data.loc[company_data["Company Name"] == selected_company, "Company Address"].iloc[0]
            except IndexError:
                company_address = ""
            company_info_default = f"{selected_company}\n{company_address}"
        else:
            st.error("No companies available. Check your Google Sheet data.")
            company_info_default = "Enter company info manually."
    else:
        st.error("Required columns ('Company Name' and 'Company Address') not found.")
        company_info_default = "Enter company info manually."
else:
    company_info_default = "Enter company info manually."

company_info = st.text_area("Company Info (line by line)", value=company_info_default, height=100, key="company_info_text", help="Enter company information, one line per detail")

# --- Other Invoice Inputs ---
customer_ref = st.text_area(
    "Customer Reference (line by line)",
    value="P.O. Number: AGFZE/CU/TAT/---/2025\nContainer Ref.: 1ST\nContainer No.: YMLU3386328\nHS Code: ",
    height=120,
    key="customer_ref_text",
    help="Enter customer reference details, one per line"
)
col1, col2 = st.columns(2)
with col1:
    invoice_number = st.text_input("Invoice Number", value="30250124", help="Enter unique invoice number")
with col2:
    invoice_date = st.date_input("Invoice Date", value=date.today(), key="invoice_date", help="Select invoice date")

# --- Bank Details Selection ---
st.subheader("Bank Details")
bank_details_type = st.selectbox(
    "Select Bank Details Currency",
    ("USD", "SAR"),
    index=0,
    key="bank_details_type"
)

# Default bank details based on selection
if bank_details_type == "SAR":
    default_bank_details = (
        "TABIB AL ARABIA TRADING CO.\n"
        "RIYAD BANK\n"
        "A/C NO:3274336199940\n"
        "IBAN NO:SA1720000003274336199940\n"
        "BIN KHALDOON ST. BRANCH\n"
        "SWIFT CODE : RIBLSARI"
    )
else:
    default_bank_details = (
        "TABIB AL ARABIA FOR ENVIRONMENTAL SERVICES CO.\n"
        "RIYAD BANK.\n"
        "DOLLAR ACCOUNT A/C NO:3274336190440\n"
        "IBAN NO:SA4920000003274336190440\n"
        "BIN KHALDOON ST. BRANCH\n"
        "SWIFT CODE:RIBLSARI"
    )

bank_details = st.text_area("Bank Details (line by line)", value=default_bank_details, height=150, key="bank_details_text", help="Bank details will auto-update based on currency selection")

# --- Invoice Items Section ---
st.subheader("Items")
items = []
num_items = st.number_input("Number of Items", min_value=1, value=1, step=1, key="num_items", help="How many items to include in this invoice")
for i in range(num_items):
    with st.expander(f"Item {i+1}", expanded=True if num_items == 1 else False):
        desc = st.text_input(f"Description {i+1}", value="Cu Birch Cliff Scrap", key=f"desc_{i}", help="Item description")
        col1, col2 = st.columns(2)
        with col1:
            qty_text = st.text_input(f"Quantity {i+1}", value="19.332", key=f"qty_{i}", help="Item quantity")
            try:
                qty = float(qty_text) if qty_text else 0.0
            except ValueError:
                st.error(f"Please enter a valid number for quantity {i+1}")
                qty = 0.0
            # LME toggle: if enabled ask for LME details; otherwise, use a base rate.
            lme_toggle = st.checkbox("Enable LME for this item?", key=f"lme_toggle_{i}")
        
        if lme_toggle:
            col3, col4 = st.columns(2)
            with col3:
                provision_lme_value_text = st.text_input("Provision LME Value (USD)", value="0.00", key=f"provision_lme_value_{i}", help="LME base value in USD")
                try:
                    provision_lme_value = float(provision_lme_value_text) if provision_lme_value_text else 0.0
                except ValueError:
                    st.error("Please enter a valid number for LME value")
                    provision_lme_value = 0.0
            with col4:
                lme_percentage_text = st.text_input("LME Percentage", value="100.00", key=f"lme_percentage_{i}", help="Percentage of LME value (40%-100%)")
                try:
                    lme_percentage = float(lme_percentage_text) if lme_percentage_text else 100.0
                    if lme_percentage < 40.0 or lme_percentage > 100.0:
                        st.warning("LME percentage should be between 40% and 100%")
                except ValueError:
                    st.error("Please enter a valid number for LME percentage")
                    lme_percentage = 100.0
            if invoice_currency == "USD":
                final_rate = provision_lme_value * (lme_percentage / 100.0)
            else:  # SAR invoice, convert USD LME to SAR first
                final_rate = provision_lme_value * sar_rate * (lme_percentage / 100.0)
            st.info(f"Calculated Rate: {final_rate:.2f} {invoice_currency}")
        else:
            provision_lme_value = None
            lme_percentage = None
            if invoice_currency == "USD":
                final_rate_text = st.text_input(f"Base Rate (USD)", value="8380.00", key=f"base_rate_{i}", help="Base rate per unit in USD")
                try:
                    final_rate = float(final_rate_text) if final_rate_text else 0.0
                except ValueError:
                    st.error("Please enter a valid number for base rate")
                    final_rate = 0.0
            else:
                final_rate_text = st.text_input(f"Base Rate (SAR)", value="8380.00", key=f"base_rate_{i}", help="Base rate per unit in SAR")
                try:
                    final_rate = float(final_rate_text) if final_rate_text else 0.0
                except ValueError:
                    st.error("Please enter a valid number for base rate")
                    final_rate = 0.0

        item_total = qty * final_rate
        st.success(f"Item Total: {item_total:.2f} {invoice_currency}")
        
        items.append({
            "desc": desc,
            "qty": qty,
            "rate": final_rate,
            "lme_applied": lme_toggle,
            "lme_percentage": lme_percentage,
            "provision_lme_value": provision_lme_value
        })

# --- Invoice Summary ---
if items:
    st.subheader("Invoice Summary")
    total_amount = sum(item['qty'] * item['rate'] for item in items)
    st.info(f"**Total Amount: {total_amount:.2f} {invoice_currency}**")
    if sar_rate and invoice_currency == "USD":
        st.info(f"**Equivalent in SAR: {total_amount * sar_rate:.2f} SAR**")
    elif sar_rate and invoice_currency == "SAR":
        st.info(f"**Equivalent in USD: {total_amount / sar_rate:.2f} USD**")

# --- Generate and Download PDF ---
if st.button("Generate Invoice PDF", type="primary", help="Click to generate and download the invoice PDF"):
    # Check if seal.png exists
    if not os.path.exists("seal.png"):
        st.warning("Note: 'seal.png' file not found. The invoice will be generated without the seal. Please place the seal.png file in the same directory as this application.")
    
    output_file_path = generate_invoice_pdf(company_info, customer_ref, invoice_number, invoice_date, bank_details, items, invoice_currency, sar_rate)
    if output_file_path and os.path.exists(output_file_path):
        with open(output_file_path, "rb") as f:
            if output_file_path.endswith('.pdf'):
                st.download_button("Download Invoice PDF", data=f.read(), file_name="invoice.pdf", mime="application/pdf")
            else:
                st.download_button("Download Invoice HTML", data=f.read(), file_name="invoice.html", mime="text/html")
                st.info("PDF generation unavailable. HTML file provided instead. You can open this in a browser and print to PDF.")

# --------------------- Batch Generation from CSV --------------------- #

st.markdown("---")
st.header("Batch Generate Invoices from CSV")
st.info(
    "Upload a CSV to generate multiple invoices at once. Required columns: "
    "'Invoice Number', 'Invoice Date' (YYYY-MM-DD), 'Currency' (USD/SAR), "
    "'SAR Rate' (for conversions), 'Customer Ref', and one of: "
    "(a) 'Company Info' or (b) 'Company Name' and 'Company Address'. Also add either a JSON 'Items' column or simple 'Description', 'Quantity', 'Rate'."
)

uploaded_file = st.file_uploader("Upload CSV", type=["csv"], help="CSV with each row as one invoice")

def safe_parse_date(value):
    try:
        if isinstance(value, date):
            return value
        return pd.to_datetime(str(value)).date()
    except Exception:
        return date.today()

def parse_items_from_row(row, currency, sar_rate_value):
    # Prefer JSON in 'Items' column: [{"desc":..., "qty":..., "rate":...}]
    if 'Items' in row and str(row['Items']).strip():
        try:
            import json
            items = json.loads(row['Items'])
            # Ensure required keys and types
            normalized = []
            for it in items:
                desc = str(it.get('desc', 'Item'))
                qty = float(it.get('qty', 0))
                rate = float(it.get('rate', 0))
                lme_applied = bool(it.get('lme_applied', False))
                lme_percentage = float(it.get('lme_percentage')) if it.get('lme_percentage') is not None else None
                provision_lme_value = float(it.get('provision_lme_value')) if it.get('provision_lme_value') is not None else None
                normalized.append({
                    "desc": desc,
                    "qty": qty,
                    "rate": rate,
                    "lme_applied": lme_applied,
                    "lme_percentage": lme_percentage,
                    "provision_lme_value": provision_lme_value
                })
            return normalized
        except Exception as e:
            st.warning(f"Failed to parse JSON Items: {e}. Falling back to simple columns.")

    # Fallback: single line item using simple columns
    desc = str(row.get('Description', 'Item'))
    try:
        qty = float(row.get('Quantity', 0))
    except Exception:
        qty = 0.0
    try:
        rate = float(row.get('Rate', 0))
    except Exception:
        rate = 0.0

    return [{
        "desc": desc,
        "qty": qty,
        "rate": rate,
        "lme_applied": False,
        "lme_percentage": None,
        "provision_lme_value": None
    }]

if uploaded_file is not None:
    try:
        df_invoices = pd.read_csv(uploaded_file, dtype=str).fillna("")
        st.success(f"Loaded {len(df_invoices)} rows from CSV.")

        max_rows = st.number_input("How many invoices to generate?", min_value=1, max_value=len(df_invoices), value=min(24, len(df_invoices)))

        if st.button("Generate All Invoices", type="primary"):
            memory_zip = io.BytesIO()
            with zipfile.ZipFile(memory_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zipf:
                for idx, row in df_invoices.head(int(max_rows)).iterrows():
                    # Company info
                    if row.get('Company Info'):
                        company_info_row = row['Company Info']
                        # Convert literal \n to real newlines
                        company_info_row = company_info_row.replace("\\n", "\n")
                    else:
                        name = row.get('Company Name', '').strip()
                        addr = row.get('Company Address', '').strip()
                        company_info_row = f"{name}\n{addr}".strip()
                        if not company_info_row:
                            company_info_row = company_info  # fallback to current UI value

                    # Customer ref
                    customer_ref_row = row.get('Customer Ref', customer_ref)
                    customer_ref_row = str(customer_ref_row).replace("\\n", "\n")

                    # Invoice number/date
                    invoice_number_row = row.get('Invoice Number', invoice_number)
                    invoice_date_row = safe_parse_date(row.get('Invoice Date', invoice_date))

                    # Currency & SAR rate
                    currency_row = row.get('Currency', invoice_currency)
                    sar_rate_value = None
                    try:
                        sar_rate_value = float(row.get('SAR Rate')) if row.get('SAR Rate') else sar_rate
                    except Exception:
                        sar_rate_value = sar_rate

                    # Bank details: pick by currency if not provided
                    if row.get('Bank Details'):
                        bank_details_row = row['Bank Details']
                        bank_details_row = str(bank_details_row).replace("\\n", "\n")
                    else:
                        if currency_row == "SAR":
                            bank_details_row = (
                                "TABIB AL ARABIA TRADING CO.\n"
                                "RIYAD BANK\n"
                                "A/C NO:3274336199940\n"
                                "IBAN NO:SA1720000003274336199940\n"
                                "BIN KHALDOON ST. BRANCH\n"
                                "SWIFT CODE : RIBLSARI"
                            )
                        else:
                            bank_details_row = (
                                "TABIB AL ARABIA FOR ENVIRONMENTAL SERVICES CO.\n"
                                "RIYAD BANK.\n"
                                "DOLLAR ACCOUNT A/C NO:3274336190440\n"
                                "IBAN NO:SA4920000003274336190440\n"
                                "BIN KHALDOON ST. BRANCH\n"
                                "SWIFT CODE:RIBLSARI"
                            )

                    # Items
                    items_row = parse_items_from_row(row, currency_row, sar_rate_value)

                    out_path = generate_invoice_pdf(
                        company_info_row,
                        customer_ref_row,
                        invoice_number_row,
                        invoice_date_row,
                        bank_details_row,
                        items_row,
                        currency_row,
                        sar_rate_value
                    )

                    # Add to zip
                    if out_path and os.path.exists(out_path):
                        arcname = f"invoice_{invoice_number_row}{'.pdf' if out_path.endswith('.pdf') else '.html'}"
                        with open(out_path, 'rb') as fh:
                            zipf.writestr(arcname, fh.read())
                        # Clean up single file to avoid clutter
                        try:
                            os.remove(out_path)
                        except Exception:
                            pass
                    else:
                        st.warning(f"Failed to generate invoice for row {idx} (Invoice Number: {invoice_number_row}).")

            memory_zip.seek(0)
            st.download_button(
                label="Download All Invoices (ZIP)",
                data=memory_zip.getvalue(),
                file_name="invoices.zip",
                mime="application/zip"
            )

    except Exception as e:
        st.error(f"Failed to process CSV: {e}")