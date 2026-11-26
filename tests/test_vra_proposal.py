from datetime import datetime, timedelta

from backend.vra_proposal import allocate


def test_rotacoes_em_base_companhia_conexao_e_descanso():
    start = datetime(2026, 9, 21, 8)
    people = [dict(id=str(i), role=role, base="MAO", status="Disponível")
              for i,role in enumerate(["Comandante","Copiloto",*(["Tripulante de Cabine"] * 4)])]

    def flight(id, a, b, minutes, company="AAA"):
        dep = start + timedelta(minutes=minutes)
        return dict(id=id, origin=a, dest=b, dep=dep, arr=dep+timedelta(hours=1), company=company)

    flights = [flight(1,"MAO","BEL",0), flight(2,"BEL","MAO",80),
               flight(3,"BEL","MAO",100,"BBB"), flight(4,"BEL","MAO",110),
               flight(5,"MAO","BEL",300), flight(6,"BEL","MAO",410),
               flight(7,"MAO","BEL",1440), flight(8,"BEL","MAO",1550)]
    assigned = allocate(people, flights)
    assert set(assigned) == {1,4,7,8}
    assert assigned[1] == assigned[4] == assigned[7] == assigned[8]
    assert len(set(assigned[1])) == 6 and not allocate(people[:-1], flights)
    assert allocate(people[::-1],flights[::-1]) == assigned
