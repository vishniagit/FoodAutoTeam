"""Reference-based image generation; credentials stay on the API server."""
import base64
import binascii
import io
import os

import httpx
from fastapi import HTTPException
from PIL import Image, ImageOps


def configured(tenant):
    return bool(os.getenv('OPENAI_API_KEY', '').strip()) and os.getenv('PACKAGING_AI_TENANT_ID') == tenant


async def generate(prompt, references, variants):
    # No automatic retry: an ambiguous timeout may already have incurred a charge.
    try:
        async with httpx.AsyncClient(timeout=180) as client:
            parameters = {'model': os.getenv('PACKAGING_AI_MODEL', 'gpt-image-1.5'),
                          'prompt': prompt, 'n': variants, 'size': '1024x1536',
                          'quality': 'medium', 'output_format': 'png'}
            headers = {'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY']}
            if references:
                response = await client.post('https://api.openai.com/v1/images/edits',
                    headers=headers, data={key: str(value) for key, value in parameters.items()},
                    files=[('image[]', (f'reference-{i}.png', data, 'image/png'))
                           for i, data in enumerate(references)])
            else:
                response = await client.post('https://api.openai.com/v1/images/generations',
                    headers=headers, json=parameters)
        if response.status_code == 429:
            raise HTTPException(429, 'Лимит ИИ-провайдера исчерпан. Повторите позже.')
        if response.status_code in (401, 403):
            raise HTTPException(503, 'Проверьте ключ и доступ к модели изображений на сервере.')
        if not response.is_success:
            raise HTTPException(502, 'ИИ-провайдер не смог создать дизайн. Попробуйте изменить задание.')
        rows = response.json()['data']
        if len(rows) != variants:
            raise ValueError('Incomplete response')
        return [normalize(row['b64_json']) for row in rows]
    except httpx.TimeoutException:
        raise HTTPException(504, 'ИИ не ответил вовремя. Проверьте сохранённые проекты перед повторным запуском.') from None
    except httpx.HTTPError:
        raise HTTPException(502, 'Не удалось связаться с ИИ-провайдером.') from None
    except (KeyError, ValueError, TypeError, binascii.Error, OSError, Image.DecompressionBombError):
        raise HTTPException(502, 'ИИ вернул некорректное изображение; проекты не сохранены.') from None


def normalize(encoded):
    if not isinstance(encoded, str) or len(encoded) > 11200000:
        raise ValueError('Image too large')
    data = base64.b64decode(encoded, validate=True)
    with Image.open(io.BytesIO(data)) as original:
        if original.format != 'PNG' or original.width * original.height > 4000000:
            raise ValueError('Unsupported image')
        image = ImageOps.contain(original.convert('RGB'), (1200, 1500))
        canvas = Image.new('RGB', (1200, 1500), 'white')
        canvas.paste(image, ((1200 - image.width) // 2, (1500 - image.height) // 2))
        output = io.BytesIO()
        canvas.save(output, format='PNG')
        return 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode()
