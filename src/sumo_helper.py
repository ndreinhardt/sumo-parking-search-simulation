import traci
import math
import json
from sumolib.net import Net

class SumoHelper():
    def __init__(self, net:Net):
        self.net = net

    def check_if_edge_is_car_friendly(self, allowed_road_types, edge_types):
        # isdisjoint ist true, wenn beide listen keinen gemeinsamen eintrag haben
        if allowed_road_types.isdisjoint(set(edge_types)):
            return False
        else:
            return True


    def find_and_save_altstadt_edges(self, city_center):
        all_edges = traci.edge.getIDList()
        altstadt_edges = {}

        for edge in all_edges:
            if edge[0] == ":":
                continue
            if self.check_if_edge_in_city(edge=edge,city_center=city_center):
                edge_pos = self.get_middle_of_edge_position(edge=edge)
                edge_length = self.net.getEdge(edge).getLength()   # in Metern
                altstadt_edges[edge] = {
                    "posx": round(edge_pos[0],3),
                    "posy": round(edge_pos[1],3),
                    "type": self.net.getEdge(edge).getType().split("|"),
                    "length": edge_length
                }
        with open("altstadt_edges.json", "w") as f:
            json.dump(altstadt_edges, f, indent=2)

        input("Edge Exporting done. Press Enter to continue: ")


    def angle_to_direction(self, angle):
        a = angle % 360  # macht aus z. B. -90 → 270
        if a < 45 or a >= 315:
            return "F"
        if a < 135:
            return "R"
        if a < 225:
            return "B"
        return "L"


    def get_edge_vektor(self, edge):
        from_junction = traci.edge.getFromJunction(edgeID=edge)
        to_junction = traci.edge.getToJunction(edgeID=edge)

        from_pos = traci.junction.getPosition(junctionID=from_junction)
        to_pos = traci.junction.getPosition(junctionID=to_junction)

        edge_vektor = (
                to_pos[0] - from_pos[0],
                to_pos[1] - from_pos[1]
            )
        
        return(edge_vektor)
        

    def get_vektor_of_two_points(self, p1, p2):
        vektor = (
                p2[0] - p1[0],
                p2[1] - p1[1]
            )
        return(vektor)


    def calc_crossproduct(self, v1, v2):
        # Skalarprodukt
        dot = v1[0] * v2[0] + v1[1] * v2[1]

        # Kreuzprodukt (z-Komponente)
        cross = v1[0] * v2[1] - v1[1] * v2[0]

        # Minus, damit positive Winkel = rechts
        angle = math.atan2(-cross, dot)

        return round(math.degrees(angle), 2)


    def get_middle_of_edge_position(self, edge):
        from_junction = traci.edge.getFromJunction(edgeID=edge)
        to_junction = traci.edge.getToJunction(edgeID=edge)

        from_pos = traci.junction.getPosition(junctionID=from_junction)
        to_pos = traci.junction.getPosition(junctionID=to_junction)

        
        #net = sumolib.net.readNet("./InTUM/simulation/ingolstadt_24h.net.xml.gz")

        #print(f"vorher {from_pos} to {to_pos}")

        #to_pos = net.getEdge(edge).getToNode().getCoord()
        #from_pos = net.getEdge(edge).getFromNode().getCoord()

        #print(f"nachher {from_pos} to {to_pos}")

        position  = (
                    round((((to_pos[0] - from_pos[0]) / 2) + from_pos[0])/1000,3),
                    round((((to_pos[1] - from_pos[1]) / 2) + from_pos[1])/1000,3)
                    )
        
        return(position)


    def get_distance_between_points(self, p1, p2):
        return(round((math.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2)),3))


    def get_distance_between_edges(self, edge1, edge2):
        middle_of_edge1 = self.get_middle_of_edge_position(edge=edge1)
        middle_of_edge2 = self.get_middle_of_edge_position(edge=edge2)

        return(self.get_distance_between_points(p1=middle_of_edge1, p2=middle_of_edge2))

    def check_if_edge_in_city(self, edge, city_center):
        pos_of_edge = self.get_middle_of_edge_position(edge=edge)
        city_center_pos = (city_center[0], city_center[1])
        city_center_radius = city_center[2]
        distance = self.get_distance_between_points(p1=city_center_pos, p2=pos_of_edge)
        if distance < city_center_radius:
            return(True)
        else:
            return(False)


    def check_if_timestamp_is_exceeded(self, now, timestamp):
        if now - timestamp > 0:
            return True
        return False