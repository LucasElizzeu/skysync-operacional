"""Prepara duas equipes de teste pelo fluxo normal da aplicação local."""
import json
import os
from datetime import date, timedelta
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, Request, build_opener

BASE = f"http://127.0.0.1:{int(os.getenv('SKYSYNC_PORT','8784'))}/api/"
PASSWORD = "SkySync@2026"


def session():
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    def call(path, data=None):
        body = json.dumps(data).encode() if data is not None else None
        request = Request(BASE+path,body,{"Content-Type":"application/json"})
        with opener.open(request,timeout=90) as response:
            return json.load(response)
    return call


def run():
    manager = session()
    manager("login",dict(role="Gestor",email="gestor@skysync.demo",password=PASSWORD))
    if manager("crew-directory")["total"]:
        print("O cadastro local já possui tripulantes.")
        return
    teams = [("MAO","AZU",["Ana","Caio","Iara","Noemi","Igor","Lia"]),
             ("GRU","TAM",["Bruno","Lucas","Sofia","Júlia","Rui","Elisa"])]
    ids=[]
    for index,(base,company,names) in enumerate(teams):
        for offset,name in enumerate(names):
            role=(["Comandante","Copiloto"]+["Tripulante de Cabine"]*4)[offset]
            member=manager("crew-directory",dict(first_name=name,last_name="Lima" if index==0 else "Costa",
                role=role,base=base,status="Disponível",company=company))
            if offset==0:
                ids.append(member["id"])
    proposal=manager("vra-proposal/recalculate",{})
    manager("vra-proposal/publish",{"crew_sha256":proposal["crew_sha256"]})
    for n,cid in enumerate(ids):
        email=("tripulante" if n==0 else "tripulante2")+"@skysync.demo"
        invitation=manager(f"crew-directory/{cid}/invitation",{"email":email})
        session()("register",dict(email=email,role="Tripulante",password=PASSWORD,invitation=invitation["code"]))
        path=f"crew-directory/{cid}/period"
        day=(date.today()+timedelta(days=n+1)).isoformat()
        reserve=dict(day=day,kind="Reserva",start="06:20",end="12:00",previous=None)
        manager(path,reserve)
        if n==0:
            previous=manager(path+"?day="+day)["entry"]
            manager(path,{**reserve,"start":"07:00","previous":previous})
        manager(path,dict(day=(date.today()+timedelta(days=n+2)).isoformat(),kind="Folga",previous=None))
    print("Duas equipes locais preparadas com voos históricos e reservas para testar a próxima jornada.")


if __name__=="__main__":
    run()
