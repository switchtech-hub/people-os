"""No admin for policies.

Deliberately, and for the same reason as the asset register. Publishing a
version closes the one it replaces, in one transaction, and an admin screen that
can create a ``PolicyVersion`` without doing that produces exactly the state the
model exists to prevent: two versions in force on the same day, with no answer
to the only question anybody asks.
"""
