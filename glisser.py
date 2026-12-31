# -*- coding: utf-8 -*-
"""Glisser-déposer de fichiers par Windows lui-même (SHDoDragDrop), comme
l'Explorateur : la cible reçoit de vrais fichiers (CF_HDROP, liste d'éléments
du shell…) et jamais un « lien » file:///. Seule la COPIE est proposée : la
cible ne peut ni déplacer ni supprimer l'original."""

import ctypes
from ctypes import wintypes

shell32 = ctypes.windll.shell32
ole32 = ctypes.windll.ole32

HRESULT = ctypes.c_long
DROPEFFECT_COPY = 1


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, texte):
        super().__init__()
        ole32.CLSIDFromString(ctypes.c_wchar_p(texte), ctypes.byref(self))


BHID_DataObject = GUID("{B8C0BD9F-ED24-455C-83E6-D5390C4FE8C4}")
IID_IDataObject = GUID("{0000010e-0000-0000-C000-000000000046}")

shell32.SHParseDisplayName.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
                                       wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
shell32.SHParseDisplayName.restype = HRESULT
shell32.SHCreateShellItemArrayFromIDLists.argtypes = [wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                                      ctypes.POINTER(ctypes.c_void_p)]
shell32.SHCreateShellItemArrayFromIDLists.restype = HRESULT
shell32.SHDoDragDrop.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                 ctypes.POINTER(wintypes.DWORD)]
shell32.SHDoDragDrop.restype = HRESULT
shell32.ILFree.argtypes = [ctypes.c_void_p]


def _methode(objet, rang, *types):
    vtable = ctypes.cast(objet, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, *types)(vtable[rang])


def _liberer(objet):
    if objet:
        _methode(objet, 2)(objet)          # IUnknown::Release


def glisser_windows(hwnd, chemins):
    """Lance le glisser ; renvoie False si Windows n'a pas pu le préparer
    (l'appelant utilise alors le glisser de Qt)."""
    pidls, tableau, donnees = [], ctypes.c_void_p(), ctypes.c_void_p()
    try:
        for c in chemins:
            p = ctypes.c_void_p()
            if shell32.SHParseDisplayName(c, None, ctypes.byref(p), 0, None) != 0 or not p:
                return False
            pidls.append(p)
        liste = (ctypes.c_void_p * len(pidls))(*[p.value for p in pidls])
        if shell32.SHCreateShellItemArrayFromIDLists(len(pidls), liste, ctypes.byref(tableau)) != 0:
            return False
        # IShellItemArray::BindToHandler (rang 3) -> IDataObject
        lier = _methode(tableau, 3, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(GUID),
                        ctypes.POINTER(ctypes.c_void_p))
        if lier(tableau, None, ctypes.byref(BHID_DataObject), ctypes.byref(IID_IDataObject),
                ctypes.byref(donnees)) != 0 or not donnees:
            return False
        effet = wintypes.DWORD(0)
        hr = shell32.SHDoDragDrop(hwnd, donnees, None, DROPEFFECT_COPY, ctypes.byref(effet))
        return hr >= 0
    except Exception:
        return False
    finally:
        _liberer(donnees.value)
        _liberer(tableau.value)
        for p in pidls:
            shell32.ILFree(p)
