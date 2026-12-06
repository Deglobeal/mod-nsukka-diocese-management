# Frontend presentation models

The `frontend/` package currently contains card-oriented presentation models used by selected pages. `frontend/cards/models/shared/` defines shared card primitives; `frontend/cards/pages/<page>/models/` defines page-specific card data; `models/types/` contains shared card types. The page areas include home, identity cards, login, organization management and registration.

Views should build backend context and may use these presentation classes to shape display data. A presentation model is not a replacement for a Django model, selector, service, form or permission check. Do not put ORM queries, authorization, validation, persistence, or business state transitions in `frontend/`. Keep presentation-only formatting simple and test it where behavior is nontrivial.
