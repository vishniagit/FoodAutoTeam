from fastapi import Depends, Response
from ...security import actor
from ...services.calculation_center import whole_workspace


def private_response(response: Response):
    response.headers['Cache-Control'] = 'no-store'


def whole_assortment(user=Depends(actor)):
    whole_workspace(user)
