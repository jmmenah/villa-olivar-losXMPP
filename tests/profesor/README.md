# Pruebas del profesor

Este directorio contiene las pruebas pytest que se publican en la rama
`evaluacion-profesor` y que cada grupo del Nivel 3 debe integrar en
su propia rama `desarrollo-nivel3`.

Las pruebas verifican el cumplimiento del contrato externo de la
Centralita y de los especialistas (formato del `DataPart`, estructura
del `InformeResolucion`, ciclo de vida de Tasks A2A, comportamiento
ante peticiones malformadas, etc.) y forman parte del **25 % de la
batería automática** descrito en `doc/HITOS_EVALUACION.md` de la
rama `desarrollo-nivel3`.

## Convenciones

- Nombres de pruebas en español:
  `test_descripcion_de_lo_que_verifica`.
- Pruebas asíncronas marcadas con `@pytest.mark.asyncio`.
- `conftest.py` agrupa los accesorios (*fixtures*) comunes a este directorio.

## Ejecución

Desde la raíz del repositorio del grupo, una vez integrada la rama
del profesor:

```bash
pip install -r requirements-evaluacion.txt
pytest tests/profesor/ -v
```

## Política

Los grupos **no deben modificar** el contenido de estas pruebas: si
una prueba no pasa, debe ajustarse la implementación del agente, no
el test. Cualquier cambio en este directorio que no sea la propia
fusión inicial se considera una modificación indebida del contrato y
se penaliza en la evaluación.
