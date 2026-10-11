import {afterEach,describe,expect,it,vi} from 'vitest';
import {NextRequest} from 'next/server';
import {proxy} from '../proxy';

afterEach(()=>vi.unstubAllEnvs());
describe('document CSP boundary',()=>{
  it('uses a fresh server nonce and replaces client supplied security headers',()=>{
    vi.stubEnv('NODE_ENV','production');
    const request=new NextRequest('http://127.0.0.1:3000/',{headers:{'x-nonce':'client-forged','Content-Security-Policy':"script-src * 'unsafe-inline'"}});
    const first=proxy(request),second=proxy(request);
    const policy=first.headers.get('Content-Security-Policy')!;
    expect(policy).not.toContain('client-forged');
    expect(policy).not.toBe(second.headers.get('Content-Security-Policy'));
    expect(first.headers.get('x-middleware-request-content-security-policy')).toBe(policy);
    const nonce=first.headers.get('x-middleware-request-x-nonce')!;
    expect(policy).toContain(`'nonce-${nonce}'`);
    const scripts=policy.split(';').find(value=>value.trim().startsWith('script-src'))!;
    expect(scripts).toContain("'strict-dynamic'");
    expect(scripts).not.toContain('unsafe-inline');
    expect(scripts).not.toContain('unsafe-eval');
    expect(policy).toContain("object-src 'none'");
    expect(policy).toContain("frame-ancestors 'none'");
    expect(policy).toContain("base-uri 'none'");
    expect(policy).toContain("connect-src 'self'");
    expect(policy).toContain("img-src 'self' data: blob:");
  });
  it('permits development tooling only in the development policy',()=>{
    vi.stubEnv('NODE_ENV','development');
    const policy=proxy(new NextRequest('http://127.0.0.1:3000/')).headers.get('Content-Security-Policy')!;
    expect(policy).toContain("'unsafe-eval'");
    expect(policy).toContain("connect-src 'self' ws: wss:");
  });
});
