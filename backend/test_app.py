import pytest
from fastapi.testclient import TestClient

from backend import app as modulo


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    """Cliente de prueba con una base de datos temporal."""
    monkeypatch.setattr(modulo, "DB", tmp_path / "prueba.db")
    with TestClient(modulo.app) as c:
        yield c


def test_salud(cliente):
    r = cliente.get("/api/salud")
    assert r.status_code == 200
    datos = r.json()
    assert datos["backend"] == "ok"
    assert datos["base"] == "ok"


def test_lecturas_filtra_por_nodo(cliente):
    for nodo in ("n1", "n2"):
        modulo.ejecutar(
            "INSERT INTO lecturas (nodo, seq, ts, lecturas) VALUES (?,?,?,?)",
            (nodo, 1, "2026-12-04T07:00:00Z", '{"intervalo_ms": 500}'),
        )
    r = cliente.get("/api/lecturas", params={"nodo": "n1"})
    assert r.status_code == 200
    assert [x["nodo"] for x in r.json()] == ["n1"]


def test_lecturas_rechaza_fecha_invalida(cliente):
    r = cliente.get("/api/lecturas", params={"desde": "ayer"})
    assert r.status_code == 422


def test_estado_muestra_el_ultimo_estado(cliente):
    modulo.ejecutar(
        "INSERT INTO estados (nodo, estado, ts) VALUES (?,?,?)",
        ("n1", "online", "2026-12-04T07:00:00Z"),
    )
    r = cliente.get("/api/estado")
    assert r.status_code == 200
    assert r.json()["nodos"][0]["estado"] == "online"


def test_validacion_de_telemetria():
    bueno = {
        "nodo": "n1",
        "seq": 1,
        "ts": "2026-12-04T07:00:00Z",
        "lecturas": {"intervalo_ms": 500},
    }
    modulo.validar_telemetria(bueno, "n1")  # no debe fallar

    malo = {**bueno, "lecturas": {"intervalo_ms": -5}}
    with pytest.raises(ValueError):
        modulo.validar_telemetria(malo, "n1")

    otro_nodo = {**bueno, "nodo": "n2"}
    with pytest.raises(ValueError):
        modulo.validar_telemetria(otro_nodo, "n1")


# --- orden manual y decisiones ---
@pytest.fixture
def con_token(monkeypatch):
    monkeypatch.setenv("API_TOKEN", "secreto-de-prueba")
    monkeypatch.setattr(modulo.cliente, "is_connected", lambda: False)
    return {"Authorization": "Bearer secreto-de-prueba"}


def test_orden_sin_token_se_rechaza(cliente, con_token):
    r = cliente.post("/api/actuador/impresora", json={"accion": "imprimir"})
    assert r.status_code == 401


def test_orden_con_token_incorrecto(cliente, con_token):
    r = cliente.post(
        "/api/actuador/impresora",
        json={"accion": "imprimir"},
        headers={"Authorization": "Bearer otro"},
    )
    assert r.status_code == 401


def test_orden_valida_sin_broker_da_503(cliente, con_token):
    r = cliente.post("/api/actuador/impresora", json={"accion": "imprimir"}, headers=con_token)
    assert r.status_code == 503


def test_orden_con_accion_invalida(cliente, con_token):
    r = cliente.post("/api/actuador/impresora", json={"accion": "explotar"}, headers=con_token)
    assert r.status_code == 422


def test_decisiones_vacio(cliente):
    r = cliente.get("/api/decisiones")
    assert r.status_code == 200
    assert r.json() == []


def test_estado_incluye_lider_actuador_y_decision(cliente):
    modulo.ejecutar(
        "INSERT INTO cluster (id, lider, ts) VALUES (1, ?, ?)",
        ("rpi", "2026-12-04T18:00:00Z"),
    )
    modulo.ejecutar(
        "INSERT INTO actuadores (actuador, estado, detalle, ts) VALUES (?,?,?,?)",
        ("impresora", "libre", "lista", "2026-12-04T18:00:00Z"),
    )
    modulo.ejecutar(
        "INSERT INTO decisiones (ts, accion, motivo, resultado) VALUES (?,?,?,?)",
        ("2026-12-04T18:00:00Z", "esperar", "sin textos", "sin accion"),
    )
    r = cliente.get("/api/estado")
    assert r.status_code == 200
    d = r.json()
    assert d["lider"]["maquina"] == "rpi"
    assert d["actuadores"][0]["estado"] == "libre"
    assert d["ultima_decision"]["accion"] == "esperar"
