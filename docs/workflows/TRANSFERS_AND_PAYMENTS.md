# Transfers, dues and unfinished areas

## Parish transfers

The transfers app implements transfer request submission and staged review through `/api/transfers/`. A request links a member to a destination parish and is reviewed by authenticated users whose organizational scope matches the requested review level. The service enforces reviewer authorization and records `TransferReview` history. Inspect `apps/transfers/services/transfer_workflow.py` and tests for current stage transitions before changing behavior.

## Dues and payments

The repository may capture or reference dues in organizational business communications, but there is no implemented payment-provider integration or end-to-end dues collection/reconciliation workflow in the installed apps. Do not document or present online dues payment as an available system capability. Confirm product requirements before implementing payments, receipts, balances or financial reports.

## Placeholder apps

`complaints` and `recognition` are installed Django apps with skeletal package structure and structural tests, but no implemented models, URL endpoints or business workflow in the current source tree. Their future scope and authority remain to be specified.
