"""Luna user-extension source. Official program files remain unchanged."""
ADAPTER_SOURCE = r'''# Loaded using Luna's supported userconfig/copyed translator extension mechanism.
import socket
import threading
from myutils.config import globalconfig
from network.server.tcpservice import TCPService
from network.server.servicecollection import APITranslate
from translator.basetranslator import basetrans
import gobject


def local_init(self, port):
    self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    self.server_socket.bind(('127.0.0.1', port))
    self.listen()


TCPService.init = local_init
_original_parse = APITranslate.parse


def local_parse(self, request):
    source = request.query.get('source', 'auto')
    if source not in ('auto', 'ja', 'en', 'ko', 'zh'):
        raise ValueError('unsupported subtitle source language')
    target = request.query.get('target', 'zh')
    if target not in ('zh','ja','en'):
        raise ValueError('unsupported subtitle target language')
    globalconfig['srclang4'] = source
    globalconfig['tgtlang4'] = target
    return _original_parse(self, request)


APITranslate.parse = local_parse


def start_local_service():
    globalconfig['networktcpenable'] = True
    gobject.base.serviceinit()


# Keep the normal startup service disabled until the loopback adapter is loaded.
_timer = threading.Timer(1.0, start_local_service)
_timer.daemon = True
_timer.start()


class TS(basetrans):
    def translate(self, content):
        return content
'''
