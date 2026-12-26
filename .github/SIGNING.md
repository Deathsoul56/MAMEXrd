# Firma de código con SignPath Foundation

El workflow `.github/workflows/release.yml` compila `MAMEXrd.exe` con Nuitka en GitHub Actions y,
si SignPath está configurado, lo firma antes de empaquetar el zip. Si no lo está, publica el
exe sin firmar (el job `sign` se omite).

## 1. Solicitar el alta (una sola vez)

1. Pide el alta del proyecto en <https://signpath.org/> (programa SignPath Foundation, open source).
2. Cuando te aprueben, en SignPath crea un **proyecto** con el slug `MAMEXrd`
   y una **signing policy** con el slug `release-signing`.
3. Conecta el proyecto con el repo (Trusted Build System: *GitHub.com*) e instala la app
   *SignPath* en GitHub si te lo pide.

## 2. Artifact configuration en SignPath

Crea una configuración de artefacto con este contenido (el artefacto de GitHub es un zip que
contiene `MAMEXrd.exe` en la raíz):

```xml
<artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
  <zip-file>
    <pe-file path="MAMEXrd.exe">
      <authenticode-sign />
    </pe-file>
  </zip-file>
</artifact-configuration>
```

## 3. Configurar el repo en GitHub

En *Settings → Secrets and variables → Actions*:

| Tipo | Nombre | Valor |
|---|---|---|
| Secret | `SIGNPATH_API_TOKEN` | Token de API del usuario CI de SignPath |
| Variable | `SIGNPATH_ORGANIZATION_ID` | ID de tu organización en SignPath |
| Variable (opcional) | `SIGNPATH_PROJECT_SLUG` | Por defecto `MAMEXrd` |
| Variable (opcional) | `SIGNPATH_SIGNING_POLICY_SLUG` | Por defecto `release-signing` |

Al definir `SIGNPATH_ORGANIZATION_ID` se activa el job de firma.

## 4. Publicar una versión

```powershell
git tag V0.4
git push origin V0.4
```

Se aceptan tags que empiecen por `v` o `V` (los existentes usan `V0.1`, `V0.2`, `V0.3`).

El workflow compila, firma, verifica la firma Authenticode, empaqueta el zip con
`scripts/package_release.py` y crea el Release en GitHub. También puede lanzarse a mano desde la
pestaña *Actions* (*Run workflow*); en ese caso solo deja el zip como artefacto.

Recuerda que `MAMEXRD_VERSION` en `ui/about_dialog.py` debe coincidir con el tag, porque el nombre
del zip sale de ahí.
