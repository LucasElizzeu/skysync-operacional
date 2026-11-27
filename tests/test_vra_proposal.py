from datetime import datetime, timedelta

from backend.vra_proposal import allocate


def test_rotacoes_em_base_companhia_conexao_e_descanso():
    start = datetime(2026, 9, 21, 8)
    people = [dict(id=str(i), role=role, base="MAO", company="AAA", status="Disponível")
              for i,role in enumerate(["Comandante","Copiloto",*(["Tripulante de Cabine"] * 4)])]

    def flight(id, a, b, minutes, company="AAA"):
        dep = start + timedelta(minutes=minutes)
        return dict(id=id, origin=a, dest=b, dep=dep, arr=dep+timedelta(hours=1), company=company)

    flights = [flight(1,"MAO","BEL",0), flight(2,"BEL","MAO",80),
               flight(3,"BEL","MAO",100,"BBB"), flight(4,"BEL","MAO",110),
               flight(5,"MAO","BEL",300), flight(6,"BEL","MAO",410),
               flight(7,"MAO","BEL",1440), flight(8,"BEL","MAO",1550)]
    assigned = allocate(people, flights)
    assert set(assigned) == {1,4,5,6,7,8}
    assert assigned[1] == assigned[4] == assigned[7] == assigned[8]
    assert len(set(assigned[1])) == 6 and not allocate(people[:-1], flights)
    assert allocate(people[::-1],flights[::-1]) == assigned


def test_tres_etapas_e_descanso_antes_da_jornada_seguinte():
    roles = ["Comandante", "Copiloto"] + ["Tripulante de Cabine"] * 4
    people = [dict(id=str(i),role=r,base="MAO",company="AAA",status="Disponível") for i,r in enumerate(roles)]
    start = datetime(2026,9,21,16)
    def leg(i, a, b, hour):
        dep = start + timedelta(hours=hour)
        return dict(id=i,origin=a,dest=b,dep=dep,arr=dep+timedelta(hours=1),company="AAA")
    flights = [leg(1,"MAO","BEL",0),leg(2,"BEL","BSB",2),leg(3,"BSB","MAO",4),
               leg(4,"MAO","BEL",12),leg(5,"BEL","MAO",14)]
    assert set(allocate(people,flights)) == {1,2,3}


def test_vinculo_da_matricula_vale_em_toda_a_semana_e_na_reserva():
    roles = ["Comandante", "Copiloto"] + ["Tripulante de Cabine"] * 4
    people = [dict(id=f"{code}{i}",role=role,base="MAO",company=code,status="Reserva")
              for code in ("AZU","GLO") for i,role in enumerate(roles)]
    flights = []
    for day, company in enumerate(("GLO","AZU","TAM","GLO")):
        for index,(origin,dest) in enumerate((("MAO","BEL"),("BEL","MAO"))):
            dep = datetime(2026,9,21+day,8+index*2)
            flights.append(dict(id=day*2+index,company=company,origin=origin,dest=dest,
                                dep=dep,arr=dep+timedelta(hours=1)))
    assigned = allocate(people,flights)
    assert set(assigned)=={0,1,2,3,6,7}
    assert all(assigned[f["id"]]==[p["id"] for p in people if p["company"]==f["company"]]
               for f in flights if f["id"] in assigned)
    people[0]["company"]=None
    assert set(allocate(people,flights))=={0,1,6,7}
