import pytest
import aiohttp
import asyncio
from asyncio import web

from _pytest import runner
from tenacity.wait import wait_base

url_centralita = "https://127.0.0.1:10000/jsonrpc"


@pytest.mark.asyncio
async def test_hito1_centralita_operativa():
    """
    Que la centralita responda a task/send
    """
    payload = {
        "jsonrpc": "2.0",
        "method": "task/send",
        "params": {
            "task" : {"id_emergencia": "TEST-001", "tipo": "incendio", "descripcion": "Fuego de prueba"},
            "type": "cfp"
        },
        "id": "1"
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(url_centralita, json=payload) as resp:
            assert resp.status == 200
            data = await resp.json()
            assert "result" in data

@pytest.mark.asyncio
async def test_hito2_y_3_despacho_a_especialista():
     """
     Valida que la centralita registra el estado de los especialistas.
     """
     alerta_id = "TEST-HITO23-001"

     # cfp para inyectar la alerta en la centralita como si lo hiciese el supervisor
     payload_alerta = {
         "jsonrpc": "2.0",
         "method": "task/send",
         "params": {
             "task": {
                 "id_emergencia" : alerta_id,
                 "tipo_emergencia" : "incendio",
                 "descripcion" : "Fuego en un coche en la Plaza de los Pueblos",
                 "nivel_gravedad" : 2
             },
             "type": "cfp"
         },
         "id" : "req-1"
     }

     async with aiohttp.ClientSession() as session:
         # Realiza el envió de la tarea a la centralita
        async with session.post(url_centralita, json=payload_alerta) as resp:
            assert resp.status == 200, "La centralita no responde al endpoint A2A"
            res_json = await resp.json()
            assert res_json.get("result",{}).get("status") in ["accepted","processing"]

        await asyncio.sleep(10)

        # Consulta del estado de la tarea para validar el registro de especialistas
        payload_estado = {
             "jsonrpc": "2.0",
             "method": "task/get",
             "params": {"task_id": alerta_id},
         "id" : "req-2"
        }

        async with session.post(url_centralita, json=payload_estado) as resp:
            assert resp.status == 200
            data = await resp.json()
            resultado = data.get("result")

            # Validar que se cumplen hitos 2 y 3

            # Que la tarea existe en la memoria de la centralita
            assert resultado, f"La tarea {alerta_id} no ha sido encontrada en la memoria de la centralita."

            # Que la tarea haya cambiado su estado internamente
            estado_actual = resultado.get("status")
            assert estado_actual in ["in_progress", "assigned","completed"] , f"El estado es incorrecto: {estado_actual}"

            # Comprueba que se haya registrado a que especialista se ha asignado
            asignado = resultado.get("assigned_to")
            assert asignado is not None and len(asignado) > 0 , "La Centralita no ha despachado la tarea a ningún especialista."

@pytest.mark.asyncio
async def test_hito4_contract_net_cancelaciones():
    """
    Tasks/cancel enviados correctamente a agentes no asignados
    """
    alerta_id = "TEST-CN-004"

    estado_falso_1 = {"recibido_cfp": False, "recibido_cancel": False}
    estado_falso_2 = {"recibido_cfp": False, "recibido_cancel": False}

    async def manejar_prueba_1(request):
        data = await request.json()
        if data.get("method") == "tasks/send":
            estado_falso_1["recibio_cfp"] = True
            # Respuesta de aceptación de realizar la tarea
            return web.json_response({"result": {"status":"accepted"}})
        elif data.get("method") == "tasks/cancel":
            estado_falso_1["recibio_cancel"] = True
            return web.json_response({"result": {"status":"cancelled"}})
        return web.json_response({"result" : "ok"})

    async def manejar_prueba_2(request):
        data = await request.json()
        if data.get("method") == "tasks/send":
            estado_falso_2["recibio_cfp"] = True
            return web.json_response({"result": {"status":"accepted"}})
        if data.get("method") == "tasks/cancel":
            estado_falso_2["recibio_cancel"] = True
            return web.json_response({ "result": {"status":"cancelled"}})

        return web.json_response({"result" : "ok"})

    app1 = web.Application()
    app1.router.add_post('/jsonrpc', manejar_prueba_1)
    runner1 = web.AppRunner(app1)
    await runner1.setup()
    site1 = web.TCPSite(runner1, "127.0.0.1", 10001)
    await site1.start()

    app2 = web.Application()
    app2.router.add_post('/jsonrpc', manejar_prueba_2)
    runner2 = web.AppRunner(app2)
    await runner2.setup()
    site2 = web.TCPSite(runner2, '127.0.0.1', 10002)
    await site2.start()

    try:

        payload_alerta = {
            "jsonrpc": "2.0",
            "method": "task/send",
            "params": {
                "task": {
                    "id_emergencia" : alerta_id,
                    "tipo_emergencia" : "incendio",
                    "descripcion" : "Fuego en un coche en la Plaza de los Pueblos",
                    "nivela_gravedad" : 3
                },
                "type": "cfp"
            },
            "id" : "req-cn"
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(url_centralita, json=payload_alerta) as resp:
                assert resp.status == 200

        await asyncio.sleep(8)

        # Comprobaciones del hito 4
        assert estado_falso_1["recibio_cfp"] is True, "El especialista 1 no recibió el anuncio."
        assert estado_falso_2["recibio_cfp"] is True, "El especialista 2 no recibió el anuncio."

        # Solo puede recibir uno la cancelación
        cancelados = [estado_falso_1["recibio_cancel"], estado_falso_2["recibio_cancel"]]

        assert cancelados.count(True) == 1, f"La centralita no canceló la tarea al agente perdedor, o canceló demasiadas. Cancelaciones : D1={estado_falso_1['recibio_cancel']}, D2={estado_falso_2['recibio_cancel']}"

        assert cancelados.count(False) == 1, "La centralita no asignó la tarea a ningún agente."

    finally:
        await runner.cleanup()
        await runner2.cleanup()


@pytest.mark.asyncio
async def test_hito6_ciclo_get_estado():
    """
    Comprobación del ciclo polling usando tasks/get.
    """

    payload = {
        "jsonrpc": "2.0",
        "method": "task/get",
        "params": {"task_id":"TEST_001"},
        "id" : "2"
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(url_centralita, json=payload) as resp:
            assert resp.status == 200