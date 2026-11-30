import traci
import math
import random
from models import ParkingAreaType
from parking_area import ParkingArea
from simconfig import SimConfig
import json
import helper

class ParkingAreaManager():
    def __init__(self, simconfig: SimConfig):
        self.simconfig = simconfig
        self.parking_areas: list[ParkingArea] = []

    def find_closest_available_parking_garage(self, edge):
        closest_parking_garage_distance = None
        closest_parking_area = None

        # find relevant parking garages
        for parking_area in self. parking_areas:
            # skip onstreet areas
            if parking_area.type == ParkingAreaType.ON_STREET:
                continue
            # skip full areas
            if parking_area.get_available() <= 0:
                continue

            # check distance & update best
            distance_to_target = helper.get_distance_between_edges(edge1=edge,edge2=parking_area.edge)
            if closest_parking_area is None or closest_parking_garage_distance > distance_to_target:
                closest_parking_garage_distance = distance_to_target
                closest_parking_area = parking_area

        return {"parking_area": closest_parking_area, "distance": closest_parking_garage_distance}


    def check_edge_for_parking_areas(self, edge) -> list[ParkingArea]:
        available = []
        for area in self.parking_areas:
            if (area.get_edge() == edge) and (area.get_available() >= 1):
                available.append(area)    
        return available

    def generate_random_target_in_altstadt(self,x,y,radius):
        # make radius smaller, so targets are close to the real city center
        radius = radius / 2.5

        angle = random.uniform(0, 2 * math.pi)
        distance = radius * math.sqrt(random.random())

        px = x + distance * math.cos(angle)
        py = y + distance * math.sin(angle)
        return px, py

    def find_closest_edge_to_position(self,x,y, edges):
        value_pairs = {}
        allowed_road_types = self.simconfig.get_allowed_road_types()
        for edge, values in edges.items():
            # print(f"edge {edge} values {values}")
            if not helper.check_if_edge_is_car_friendly(allowed_road_types=allowed_road_types, edge_types=values["type"]):
                continue
            distance = math.dist((x, y), (values["posx"], values["posy"]))
            value_pairs[edge] = distance

        return min(value_pairs, key=value_pairs.get)



    def init_parking_areas(self):
        parking_area_id_counter = 0
        initial_occupacity = self.simconfig.get_initial_occupacity()

        # _init_off_street_parking_areas
        off_street_parking_areas = []
        off_street_amount = 0
        edge_list_with_capacities = self.simconfig.get_off_street_parking_areas()

        for area in edge_list_with_capacities:
            costs = self.simconfig.get_off_street_parking_costs()
            area_type = ParkingAreaType.OFF_STREET
            new_parking_area = ParkingArea(capacity=area["amount"], costs=costs, edge=area["edge"], 
                                            type=area_type, pid=parking_area_id_counter, initial_occupacity=initial_occupacity, name=area["name"])
            parking_area_id_counter +=1
            off_street_amount += area["amount"]
            off_street_parking_areas.append(new_parking_area)

        print(f"InitParkingAreas: added {len(off_street_parking_areas)} off_street parking areas with {off_street_amount} total slots")


        # _init_on_street_parking_areas
        on_street_parking_areas = []
        on_street_amount = 0
        edge_list_with_capacities = {}

        for parking_area in self.simconfig.get_on_street_parking_areas():
            road_sections = {edge: 0 for edge in parking_area["edge"]}
            for _ in range(parking_area["amount"]):
                # find road section with minimal amount
                edge = min(road_sections, key=road_sections.get)
                # plus 1
                road_sections[edge] += 1
            # remove edges without parking area
            road_sections = {k: v for k, v in road_sections.items() if v != 0}
            edge_list_with_capacities.update(road_sections)

        for edge, capacity in edge_list_with_capacities.items(): 
            costs = self.simconfig.get_on_street_parking_costs()
            area_type = ParkingAreaType.ON_STREET
            new_parking_area = ParkingArea(capacity=capacity, costs=costs, edge=edge,
                                           type=area_type, pid=parking_area_id_counter, initial_occupacity=initial_occupacity)
            parking_area_id_counter +=1
            on_street_amount += capacity
            on_street_parking_areas.append(new_parking_area)


        print(f"InitParkingAreas: added {len(on_street_parking_areas)} on_street parking areas with {on_street_amount} total slots")

        self.parking_areas = on_street_parking_areas  + off_street_parking_areas

        if self.simconfig.get_debug_mode():
            for area in self.parking_areas:
                area.add_poi()
            print(f"InitParkingAreas: added POIs to all Parking areas")

        # add city center marker
        # if self.simconfig.get_debug_mode():
        #     city_center = self.simconfig.get_city_center()
        #     traci.poi.add(color=(0,155,0,255), x=city_center[0], y=city_center[1], poiID="city_center", 
        #                         poiType="marker", width=city_center[2]*2, height=city_center[2]*2, layer=0)

    def park_vehicle(self, area_id, release_timestamp):
        area = next(
                    (a for a in self.parking_areas
                    if a.area_id == area_id),
                    None
                )
        area.reservate_parking_slot(release_timestamp=release_timestamp)


    def get_overall_parking_area_occupacity(self):
        on_street_nominal_max = 0
        on_street_nominal_occupacity = 0
        off_street_nominal_max = 0
        off_street_nominal_occupacity = 0

        for area in self.parking_areas:
            if area.get_type() == ParkingAreaType.ON_STREET:
                on_street_nominal_max += area.get_capacity()
                on_street_nominal_occupacity += area.get_occupacity()
            elif area.get_type() == ParkingAreaType.OFF_STREET:
                off_street_nominal_max += area.get_capacity()
                off_street_nominal_occupacity += area.get_occupacity()
        
        # calc on street metrics
        if on_street_nominal_max == 0:
            on_street_share = 0
        else:
            on_street_share = round(on_street_nominal_occupacity / on_street_nominal_max * 100)
        
         # calc off street metrics
        if off_street_nominal_max == 0:
            off_street_share = 0
        else:
            off_street_share = round(off_street_nominal_occupacity / off_street_nominal_max * 100)

        # calc global metrics
        global_nominal_max = on_street_nominal_max + off_street_nominal_max
        global_nominal_occupacity = on_street_nominal_occupacity + off_street_nominal_occupacity

        if global_nominal_max == 0:
            global_share = 0
        else:
            global_share = round(global_nominal_occupacity / global_nominal_max * 100)

        data = {"on_street_nominal_max": on_street_nominal_max,
                "on_street_nominal_occupacity": on_street_nominal_occupacity,
                "on_street_occupacity_share": on_street_share,
                "off_street_nominal_max": off_street_nominal_max,
                "off_street_nominal_occupacity": off_street_nominal_occupacity,
                "off_street_occupacity_share": off_street_share,
                "global_nominal_max": global_nominal_max,
                "global_nominal_occupacity": global_nominal_occupacity,
                "global_occupacity_share": global_share}
        
        return(data)
    
    def clear_parking_areas(self, time_now):
        global_releases = 0
        for area in self.parking_areas:
            area_releases = 0
            delete_timestamps = []
            release_timestamps = area.get_release_timestamps() 
            for timestamp in release_timestamps:
                if time_now >= timestamp:
                    area_releases +=1
                    delete_timestamps.append(timestamp)

            area.release_parking_slots(area_releases)
            for remove in delete_timestamps:
                area.remove_release_timestamp(remove)
            global_releases += area_releases

            if self.simconfig.get_debug_mode():
                area.update_poi_image()