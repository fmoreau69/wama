from django.contrib import admin

from .models import OrgUnit, UserFunction, Project, ProjectMembership, Manifest


class ProjectMembershipInline(admin.TabularInline):
    model = ProjectMembership
    extra = 1
    autocomplete_fields = ('user', 'org')


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'owner_org', 'lead')
    list_filter = ('owner_org',)
    search_fields = ('name', 'code')
    autocomplete_fields = ('owner_org', 'lead', 'owner')
    inlines = [ProjectMembershipInline]

    def save_model(self, request, obj, form, change):
        from .services.projects import facts
        if change:                                       # verrouillé AVANT de lire : le geste d'un autre, en cours, est à lui
            Project.objects.select_for_update().filter(pk=obj.pk).first()
        request.project_before = facts(obj) if change else {}
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        # Le manifeste et l'histoire suivent chaque modification, membres compris (`WAMA_COLLABORATION §4.9`).
        super().save_related(request, form, formsets, change)
        from .services.projects import note_administration, write_manifest
        note_administration(form.instance, request.project_before, request.user)
        try:
            write_manifest(form.instance)
        except ValueError as exc:               # un code hors du vocabulaire des clés, la clé d'un autre
            self.message_user(request, f"Projet enregistré, son manifeste non : {exc}", level='WARNING')


@admin.register(OrgUnit)
class OrgUnitAdmin(admin.ModelAdmin):
    # `authority` visible ET filtrable : deux unités homonymes ne se distinguent QUE par elle
    # (§8.6). Une colonne « code » seule redeviendrait ambiguë à l'œil dès le 2ᵉ établissement.
    list_display = ('name', 'code', 'authority', 'unit_type', 'parent', 'source')
    list_filter = ('unit_type', 'source', 'authority')
    search_fields = ('name', 'code')
    autocomplete_fields = ('parent',)


@admin.register(UserFunction)
class UserFunctionAdmin(admin.ModelAdmin):
    list_display = ('name', 'key', 'category', 'owner', 'visibility', 'scope_org_unit')
    list_filter = ('category', 'visibility')
    search_fields = ('name', 'key', 'description')


@admin.register(Manifest)
class ManifestAdmin(admin.ModelAdmin):
    list_display = ('manifest_kind', 'key', 'name', 'world', 'visibility', 'is_valid', 'updated_at')
    list_filter = ('manifest_kind', 'world', 'visibility')
    search_fields = ('key', 'name', 'description')
    readonly_fields = ('created_at', 'updated_at', 'errors')
