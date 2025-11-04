import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import asyncio
import random
from pydantic import BaseModel
from typing import List, Optional, Any, Dict
import uuid
import time
import json

app = FastAPI(title="Crane Calculation Service")

# Добавляем CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class UpdateCalculationRequest(BaseModel):
    craneOrderId: str
    totalCalculationResult: Optional[float] = None
    cargoResults: List[dict] = []
    authToken: str = "secret12345"

    class Config:
        # Это позволит использовать псевдонимы для полей
        populate_by_name = True
        # Указываем, что хотим использовать camelCase при сериализации в JSON
        json_encoders = {
            # Не нужно явно указывать, так как мы будем формировать словарь вручную
        }

class CargoCalculationResult(BaseModel):
    cargo_id: str
    calculation_result: Optional[float] = None

# Модели данных с более гибкой валидацией
class CargoRequest(BaseModel):
    id: str  # Изменяем на str для гибкости
    weight: float


class CalculationRequest(BaseModel):
    crane_order_id: str  # Изменяем на str для гибкости
    lifting_height: Optional[float] = None
    lifting_speed: Optional[float] = None
    jib_outreach: Optional[float] = None
    cargos: List[CargoRequest] = []


class CargoResult(BaseModel):
    cargo_id: str
    calculation_result: Optional[float] = None


class CalculationResponse(BaseModel):
    crane_order_id: str
    is_success: bool
    total_calculation_result: Optional[float] = None
    cargo_results: List[CargoResult] = []


@app.post("/calculate", response_model=CalculationResponse)
async def calculate_crane_productivity(request: CalculationRequest):
    """
    Эндпоинт для расчета производительности крана с задержкой 5-10 секунд
    """
    print("=== CALCULATION REQUEST RECEIVED ===")
    print(f"Crane Order ID: {request.crane_order_id}")
    print(f"Lifting Height: {request.lifting_height}")
    print(f"Lifting Speed: {request.lifting_speed}")
    print(f"Jib Outreach: {request.jib_outreach}")
    print(f"Cargos count: {len(request.cargos)}")

    # Имитация задержки 5-10 секунд
    delay = random.uniform(5, 10)
    print(f"Simulating delay: {delay:.2f} seconds")
    await asyncio.sleep(delay)

    # Случайный результат (90% успех, 10% неудача)
    is_success = random.random() < 0.9
    print(f"Calculation success: {is_success}")

    # Проверяем, что все необходимые параметры присутствуют
    if (request.lifting_height is None or request.lifting_speed is None
            or request.jib_outreach is None):
        print("Missing required parameters for calculation")

        # Отправляем неудачный результат обратно в ASP.NET
        await send_results_to_aspnet(
            request.crane_order_id,
            None,
            [{"cargo_id": cargo.id, "calculation_result": None} for cargo in request.cargos],
            is_success=False
        )

        return CalculationResponse(
            crane_order_id=request.crane_order_id,
            is_success=False,
            total_calculation_result=None,
            cargo_results=[
                CargoResult(cargo_id=cargo.id, calculation_result=None)
                for cargo in request.cargos
            ]
        )

    if not is_success:
        print("Random failure - returning null results")

        # Отправляем неудачный результат обратно в ASP.NET
        await send_results_to_aspnet(
            request.crane_order_id,
            None,
            [{"cargo_id": cargo.id, "calculation_result": None} for cargo in request.cargos],
            is_success=False
        )

        return CalculationResponse(
            crane_order_id=request.crane_order_id,
            is_success=False,
            total_calculation_result=None,
            cargo_results=[
                CargoResult(cargo_id=cargo.id, calculation_result=None)
                for cargo in request.cargos
            ]
        )

    # Выполняем расчет
    try:
        print("Performing calculation...")

        # Константы
        kV = 0.85
        tR = 0.5
        vT = 30
        vD = 30
        n1 = 1
        n = 2
        kSov = 1.0

        # Расчет времени цикла
        lD = request.jib_outreach * 0.5
        tM = 2.5 * (request.lifting_height / request.lifting_speed) + 2 * (
                    request.jib_outreach / vT + lD / vD + n1 / n) * kSov
        tC = tM + tR

        # Для каждого груза рассчитываем производительность
        cargo_results = []
        total_productivity = 0.0

        for cargo in request.cargos:
            productivity = 60 * cargo.weight * kV / tC
            calculation_result = round(productivity, 2)
            cargo_results.append(CargoResult(
                cargo_id=cargo.id,
                calculation_result=calculation_result
            ))
            total_productivity += calculation_result

        result = CalculationResponse(
            crane_order_id=request.crane_order_id,
            is_success=True,
            total_calculation_result=round(total_productivity, 2),
            cargo_results=cargo_results
        )

        print(f"Calculation completed successfully. Total result: {result.total_calculation_result}")

        # Отправляем успешный результат обратно в ASP.NET
        await send_results_to_aspnet(
            request.crane_order_id,
            result.total_calculation_result,
            [{"cargo_id": cr.cargo_id, "calculation_result": cr.calculation_result} for cr in cargo_results],
            is_success=True
        )

        return result

    except Exception as e:
        print(f"Calculation error: {str(e)}")

        # Отправляем ошибку обратно в ASP.NET
        await send_results_to_aspnet(
            request.crane_order_id,
            None,
            [{"cargo_id": cargo.id, "calculation_result": None} for cargo in request.cargos],
            is_success=False
        )

        return CalculationResponse(
            crane_order_id=request.crane_order_id,
            is_success=False,
            total_calculation_result=None,
            cargo_results=[
                CargoResult(cargo_id=cargo.id, calculation_result=None)
                for cargo in request.cargos
            ]
        )


async def send_results_to_aspnet(crane_order_id: str, total_result: Optional[float],
                                 cargo_results: List[dict], is_success: bool):
    """
    Отправляет результаты расчета обратно в ASP.NET приложение
    """
    try:
        aspnet_url = "http://localhost:5069/api/crane-order/update-calculation"

        # Подготовка данных для отправки в ТОЧНОМ формате, который ожидает ASP.NET
        update_data = {
            "craneOrderId": crane_order_id,
            "totalCalculationResult": total_result if is_success else None,
            "cargoResults": [
                {
                    "cargoId": cargo_result["cargo_id"],
                    "calculationResult": cargo_result["calculation_result"]
                }
                for cargo_result in cargo_results
            ],
            "authToken": "secret12345"
        }

        print(f"Sending update to ASP.NET: {json.dumps(update_data, indent=2)}")

        async with httpx.AsyncClient(timeout=30.0) as client:
            # Явно указываем заголовки
            headers = {
                "Content-Type": "application/json",
                "Accept": "*/*"
            }

            response = await client.post(
                aspnet_url,
                json=update_data,
                headers=headers
            )

            if response.status_code == 200:
                print(f"Successfully sent results to ASP.NET for order {crane_order_id}")
                print(f"ASP.NET response: {response.text}")
            else:
                print(f"Failed to send results to ASP.NET. Status: {response.status_code}")
                print(f"ASP.NET response body: {response.text}")
                print(f"ASP.NET response headers: {dict(response.headers)}")

    except Exception as e:
        print(f"Error sending results to ASP.NET: {str(e)}")


# Эндпоинт для тестирования - принимает любые JSON данные
@app.post("/debug")
async def debug_endpoint(data: Dict[Any, Any]):
    print("=== DEBUG REQUEST ===")
    print(f"Received data: {json.dumps(data, indent=2)}")
    return {"received": data, "message": "Data received successfully"}


@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": time.time()}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")