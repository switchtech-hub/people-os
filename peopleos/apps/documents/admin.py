"""Document-type admin.

Which documents the Group files is a fact HR owns, and it has had nowhere to be
entered since Step 3.1 built the model: the vault works and its type table is
empty, so nothing can be filed. Three lines fix that.

Only the types are editable here. Documents themselves are not registered on
purpose - the admin bypasses every view mixin this codebase relies on, so
registering `Document` would put a route to somebody's passport behind a
different set of rules from the one Step 3.4 was written to enforce, and would
leave no access-log entry when it was used.
"""

from django.contrib import admin

from peopleos.apps.core.admin import SuperuserOnlyAdmin
from peopleos.apps.documents.models import DocumentType


@admin.register(DocumentType)
class DocumentTypeAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "expires", "is_mandatory", "retention_basis", "retention_years", "is_active"]
    list_filter = ["is_active", "expires", "is_mandatory", "retention_basis"]
    search_fields = ["name"]
