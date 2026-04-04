"""
Pruebas de la lógica de la centralita - Villa Olivar (Nivel 1)

Autor(es): Víctor Jiménez Martos vjm00012@red.ujaen.es
Grupo: losxmpp
"""

import re
import pytest
from sqlalchemy import false

from logica import logica_centralita

# ___ HITO 1 ___

def test_clasificar_emergencia_derrame():
    """La función de clasificación recibe datos de un derrame químico y devuelve prioridad alta o crítica"""
    prioridad = logica_centralita.clasificar_emergencia(tipo_emergencia="derrame_quimico")
    assert prioridad in ["alta","critica"]


    # Comprobar texto que determina la gravedad, si es amoniaco o toxico debe ser crítico
    prioridad_critica = logica_centralita.clasificar_emergencia(tipo_emergencia="derrame_quimico", descripcion="Fuga amoniaco")
    assert prioridad_critica == "critica"

    prioridad_critica2 = logica_centralita.clasificar_emergencia(tipo_emergencia="derrame_quimico", descripcion="Fuga gas toxico")
    assert prioridad_critica2 == "critica"


def test_clasificar_emergencia_accidente_leve():
    """La función de clasificación recibe un accidente de tráfico sin heridos y devuelve prioridad baja o alta"""
    prioridad = logica_centralita.clasificar_emergencia(tipo_emergencia="accidente_trafico",heridos_estimados=0)
    assert prioridad in ["baja","media"]


def test_determinar_destinatarios():
    """Con una alerta clasificada como derrame_quimico, la funcion despacho devuelve una lista que incluye bomberos como destinatarios"""
    destinatarios = logica_centralita.determinar_destinatarios(tipo_emergencia="derrame_quimico")
    assert "bomberos" in destinatarios


def test_generar_id_emergencia_formato():
    """El identificador generado sigue el formato INC-AAAA-NNN"""
    id_generado = logica_centralita.generar_id_emergencia(secuencial=40)
    # Tomo el string como raw string, y comprobamos que después de INC-, se pongan 4 numeros, luego -, y 3 numeros.
    patron = r"^INC-\d{4}-\d{3}$"
    assert re.match(patron, id_generado) is not None, f"El ID '{id_generado}' no es valido"

# ___ HITO 6 ___

def test_cobertura_caminos_correctos():
    """verificar comportamiento con datos válidos"""

    # Clasificar emergencia
    assert logica_centralita.clasificar_emergencia("incendio", heridos_estimados=2) == "critica"
    assert logica_centralita.clasificar_emergencia("inundacion") == "alta"

    # Determinar destinatarios disponibles
    servicios = {"bomberos": ["bomb@host"], "policia": ["pol@host1", "pol@host2"]}
    objetivos = ("bomberos", "policia")

    resultado = logica_centralita.determinar_destinatarios_disponibles(servicios, objetivos)
    assert len(resultado) == 2
    assert ("bomberos", "bomb@host") in resultado

    estados = {"bomb@host": "finalizado", "pol@host": "finalizado"}
    destinos = ["bomb@host", "pol@host"]

    assert logica_centralita.todos_agentes_finalizados(estados, destinos) is True


    assert logica_centralita.debe_forzar_cierre_por_timeout(inicio_seguimiento=100.0, ahora=150.0, timeout_segundos=40.0) is True


def test_cobertura_casos_limite():
    """Prueba de caso límite, datos vacíos, valores de fuera de rango, tipos incorrectos"""

    # tipos desconocidos devuelven media y destinatario bombero por defecto
    assert logica_centralita.clasificar_emergencia("lluvia de meteoritos") == "media"
    assert logica_centralita.determinar_destinatarios("") == ["bomberos"]

    # determinar destinatarios disponibles con objetivos no disponibles
    servicios = {"bomberos" : ["bomb@host"]}
    objetivos = ("sanitario",)
    assert logica_centralita.determinar_destinatarios_disponibles(servicios,objetivos) == []

    # todos_agentes_finalizados con alguien sin terminar
    estados = {"bomb@host": "actuando", "pol@host": "finalizado"}
    assert logica_centralita.todos_agentes_finalizados(estados, ["bomb@host", "pol@host"]) is False

    # La lista de destinatarios esta vacia
    assert logica_centralita.todos_agentes_finalizados(estados,[]) is False

    # forzar_cierre_por_timeout cuando no hay inicio
    assert logica_centralita.debe_forzar_cierre_por_timeout(None,150.0, 40.0) is False

    # No ha pasado suficiente tiempo
    assert logica_centralita.debe_forzar_cierre_por_timeout(100.0,110.0,40.0) is False


def test_typing_hints_presentes():
    """Incluye indicaciones de tipo en sus parámetros y en el valor de retorno"""

    funciones = [logica_centralita.clasificar_emergencia,
                 logica_centralita.determinar_destinatarios,
                 logica_centralita.determinar_destinatarios_disponibles,
                 logica_centralita.todos_agentes_finalizados,
                 logica_centralita.debe_forzar_cierre_por_timeout,
                 logica_centralita.generar_id_emergencia]

    # Comprueba para cada funcion las indicaciones con __annotations__
    for func in funciones:
        assert func.__annotations__, f"Faltan indicaciones de tipo en {func.__name__}"
        assert 'return' in func.__annotations__, f"Falta indicaciones de retorno en {func.__name__}"


def test_docstring_presentes():
    """Las funciones y clases públicas incluyen una cadena de documentación no vacía"""
    funciones = [logica_centralita.clasificar_emergencia,
                 logica_centralita.determinar_destinatarios,
                 logica_centralita.determinar_destinatarios_disponibles,
                 logica_centralita.todos_agentes_finalizados,
                 logica_centralita.debe_forzar_cierre_por_timeout,
                 logica_centralita.generar_id_emergencia]

    for func in funciones:
        assert func.__doc__, f"Falta documentación (docstring) en la funcion {func.__name__}"
