"""DEV-ONLY scratch: build a synthetic regulatory PDF to exercise the parser.

Not part of the deliverable — kept out of the repo. Run:
    python scripts/_devmake_test_pdf.py /tmp/demo.pdf
"""
import sys

import fitz

HTML = """
<h1>Cross-Border Payments Operating Manual</h1>
<p>This manual sets out the operational requirements for the processing of cross-border
payment instructions. It applies to all payment operations staff and to any third party
acting on behalf of the institution in the initiation, repair or release of payment
instructions.</p>

<h2>1 Scope and application</h2>
<p>These requirements apply to all outbound and inbound cross-border payment instructions
irrespective of channel, currency or settlement method. Domestic instructions are covered
by the Domestic Payments Manual and are out of scope for this document.</p>
<p>1.1 The institution must apply these requirements from the effective date stated on the
cover page. Where a local regulation imposes a stricter obligation, the stricter obligation
prevails and the deviation must be recorded in the local control register.</p>

<h2>2 Definitions</h2>
<p>2.1 Beneficiary means the party identified in the payment instruction as the ultimate
recipient of funds.</p>
<p>2.2 Value date means the date on which the funds are made available to the beneficiary
in accordance with the applicable settlement convention.</p>
<p>2.3 Straight-through processing refers to the end-to-end handling of a payment
instruction without manual intervention of any kind.</p>

<h2>3 Message construction</h2>
<h3>3.1 Mandatory fields</h3>
<p>Every outbound instruction must carry a complete and validated set of mandatory fields.
An instruction that fails mandatory field validation must be rejected at the point of
capture and must not be queued for repair.</p>
<table>
  <tr><th>Field</th><th>Name</th><th>Format</th><th>Mandatory</th></tr>
  <tr><td>20</td><td>Sender's Reference</td><td>16x</td><td>Yes</td></tr>
  <tr><td>32A</td><td>Value Date / Currency / Amount</td><td>6!n3!a15d</td><td>Yes</td></tr>
  <tr><td>50K</td><td>Ordering Customer</td><td>4*35x</td><td>Yes</td></tr>
  <tr><td>59</td><td>Beneficiary Customer</td><td>4*35x</td><td>Yes</td></tr>
  <tr><td>71A</td><td>Details of Charges</td><td>3!a</td><td>No</td></tr>
</table>
<p>Warning: a value date in the past will be rejected by the settlement engine without
notification to the originating branch, and the instruction will not be requeued.</p>

<h3>3.2 Value date rules</h3>
<p>3.2.1 The value date in field 32A must be a valid banking day in the currency of
settlement. Where the requested value date falls on a non-banking day, the instruction
must be dated to the next available banking day and the originator must be informed
before release.</p>
<p>3.2.2 Back-valued instructions may not be released without the written approval of the
head of payment operations. Approval must be retained for seven years.</p>
<p>Note: the banking-day calendar is maintained centrally and is refreshed at 22:00 UTC
each day.</p>

<h2>4 Beneficiary data</h2>
<p>The following data elements are required for every cross-border instruction above the
reporting threshold:</p>
<ul>
  <li>Beneficiary full legal name, as registered with the beneficiary institution.</li>
  <li>Beneficiary account number or IBAN, validated against the national check-digit
      scheme where one exists.</li>
  <li>Beneficiary institution BIC, verified against the current directory.</li>
  <li>Beneficiary address, including country, for all instructions above 10,000 EUR.</li>
</ul>
<p>Instructions that omit the beneficiary address above the threshold must be repaired
before release. Repair must follow the four-eyes principle described in section 5.</p>

<h2>5 Release and four-eyes control</h2>
<p>5.1 Every repaired instruction must be released by a second authorised operator who was
not involved in the repair. The releasing operator must confirm the beneficiary details
against the underlying commercial docu-
mentation.</p>
<p>5.2 To release an instruction the operator must complete the following steps:
1. Open the instruction in the release queue. 2. Verify the beneficiary name, account and
address against the supporting documentation. 3. Confirm the charge-bearer code.
4. Apply the release and record the reference in the daily control log.</p>
<p>Important: an operator may not release an instruction they captured or repaired, except
where a documented single-operator waiver is in force for the branch.</p>

<h2>Annex A Reporting thresholds</h2>
<p>The reporting thresholds referred to in section 4 are set out below and are reviewed
annually by the compliance function.</p>
<table>
  <tr><th>Corridor</th><th>Threshold</th><th>Report to</th></tr>
  <tr><td>Intra-EEA</td><td>10,000 EUR</td><td>Local FIU</td></tr>
  <tr><td>Non-EEA</td><td>1,000 EUR</td><td>Local FIU</td></tr>
</table>
"""

CSS = """
body { font-family: sans-serif; font-size: 10px; line-height: 1.35; }
h1 { font-size: 19px; font-weight: bold; }
h2 { font-size: 13px; font-weight: bold; }
h3 { font-size: 11px; font-weight: bold; }
table { border: 1px solid black; border-collapse: collapse; font-size: 9px; }
td, th { border: 1px solid black; padding: 3px; }
"""


def build(out: str, repeat: int = 2) -> None:
    """Write a synthetic manual to `out`. `repeat` controls length.

    The default repeats the body twice so the document runs past three pages — below that
    the >60%-of-pages rule cannot infer a running header, and header stripping goes
    untested.
    """
    story = fitz.Story(html=HTML * max(1, repeat), user_css=CSS)
    writer = fitz.DocumentWriter(out)
    page_rect = fitz.paper_rect("a4")
    body = page_rect + (56, 70, -56, -60)
    more, pno = True, 0
    while more:
        pno += 1
        dev = writer.begin_page(page_rect)
        more, _ = story.place(body)
        story.draw(dev)
        writer.end_page()
    writer.close()

    # Running header/footer added afterwards so every page carries the same lines —
    # exactly the noise the extractor has to drop.
    doc = fitz.open(out)
    for n, page in enumerate(doc, start=1):
        page.insert_text((56, 40), "Cross-Border Payments Operating Manual — Internal",
                         fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
        page.insert_text((56, page.rect.height - 40), f"Page {n} of {doc.page_count}",
                         fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
    doc.save(out, incremental=True, encryption=fitz.PDF_ENCRYPT_KEEP)
    print(f"{out}: {doc.page_count} pages")
    doc.close()


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "/tmp/demo.pdf")
