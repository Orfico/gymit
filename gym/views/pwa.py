from django.http import HttpResponse

# ─── PWA ──────────────────────────────────────────────────────────────────────

def service_worker(request):
    """
    Serve il service worker dalla root (/sw.js) in modo che possa
    controllare l'intero sito. Un SW servito da /static/ non può
    avere scope /, quindi serve questa view dedicata.
    """
    import os

    from django.contrib.staticfiles import finders
    sw_path = finders.find('gym/sw.js')
    if sw_path and os.path.exists(sw_path):
        with open(sw_path, 'r') as f:
            content = f.read()
    else:
        content = ''
    response = HttpResponse(content, content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    return response
