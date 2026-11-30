# IBAN check: bank details against the registry

## What the check does

The `iban` check compares the payee IBAN on the invoice (BT-84, Bankverbindung des Zahlungsempfängers)
with the supplier's bank accounts in the registry (Kreditorenstammdaten). It first validates the IBAN's
format and check digits (ISO 13616, mod 97). The supplier is found by the seller's VAT ID
(USt-IdNr., BT-31).

## When it fails or warns

- **Failed, possible bank-detail fraud:** the IBAN is valid but is not a verified account of this
  supplier. This is the most common pattern of invoice fraud (Rechnungsbetrug, CEO fraud with changed
  bank details, "Kontoänderungsbetrug"). The invoice is `blocked`.
- **Failed, invalid IBAN:** wrong format or check digits. Often a typing error, sometimes a forgery.
- **Warning `no_payee_iban`:** the invoice names no IBAN, for example because it is paid by direct
  debit (Lastschrift, SEPA-Mandat). Check how it will be paid.
- **Warning `multiple_payee_ibans`:** the invoice names more than one IBAN; only the first is checked.
- **Failed, no verified account:** the supplier exists but has no verified bank account yet.
- **Account holder name (Kontoinhaber, XML invoices):** a payee name that is not the supplier's
  warns on a verified IBAN. With a new, invalid or missing IBAN it fails: likely fraud.

## How to resolve a changed IBAN

A changed IBAN of a known supplier opens a bank change request (Bankverbindungsänderung). It cannot
be overridden: approval and override stay blocked while the request is open or rejected.

1. Do not pay to the new IBAN, and do not trust contact details printed on the invoice or in an
   email that announces the change.
2. Call the supplier on the phone number from the master data (Stammdaten), not from the invoice,
   and ask the accounts department to confirm the change.
3. A second user with the approver role records the call-back (person called, note) and confirms
   the request (four eyes, Vier-Augen-Prinzip). Only then is the account added to the registry, and
   the blocked invoice runs its checks again.
4. If the supplier denies the change: reject the request and the invoice, keep it as evidence, and
   report it to the security team.

## Foreign IBANs

A German supplier with a foreign IBAN (for example a Lithuanian or Cypriot account) is not wrong in
itself, but it is a classic fraud signal. Treat it like a changed IBAN: verify by phone first.
