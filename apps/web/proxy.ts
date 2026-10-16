import {NextRequest,NextResponse} from 'next/server';

export function proxy(request:NextRequest){
  // PhotoCraft is a pinned, self-hosted WASM application. Scope its standalone
  // loader and same-origin embedding policy to this vendor directory only.
  if(request.nextUrl.pathname.startsWith('/vendor/photocraft/')){
    const response=NextResponse.next();
    response.headers.set('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; connect-src 'self' blob:; img-src 'self' data: blob:; font-src 'self' data:; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'");
    return response;
  }
  const nonce=Buffer.from(crypto.randomUUID()).toString('base64');
  const development=process.env.NODE_ENV==='development';
  const policy=[
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development?" 'unsafe-eval'":''}`,
    // Composition previews use React style attributes. Scripts never allow unsafe-inline.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https://*.wbbasket.ru https://*.wb.ru https://cdn1.ozone.ru https://cdn2.ozone.ru https://ir.ozone.ru",
    "font-src 'self'",
    `connect-src 'self'${development?' ws: wss:':''}`,
    "worker-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join('; ');
  const headers=new Headers(request.headers);
  // Never trust a client-provided nonce or policy.
  headers.set('x-nonce',nonce);
  headers.set('Content-Security-Policy',policy);
  const response=NextResponse.next({request:{headers}});
  response.headers.set('Content-Security-Policy',policy);
  return response;
}

export const config={matcher:['/((?!api|_next/static|_next/image|favicon.ico|sw.js|manifest.webmanifest|icon-).*)']};
