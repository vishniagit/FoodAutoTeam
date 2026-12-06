from fastapi import Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from ...security import actor
from ...services.calculation_center import whole_workspace


def private_response(response: Response):
    response.headers['Cache-Control'] = 'no-store'


def whole_assortment(user=Depends(actor)):
    whole_workspace(user)


class PrivateUploadRoute(APIRoute):
    """Keep uploaded documents and private field values out of validation responses."""
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                detail = [{'loc': error['loc'], 'msg': error['msg'], 'type': error['type']} for error in exc.errors()]
                raise HTTPException(422, detail, headers={'Cache-Control': 'no-store'}) from None

        return route
