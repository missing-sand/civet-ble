class CivetCallback:
    """A CivetCallback is an objet that interacts with one specific Civet
    instance and that gets triggered every time its notification handler gets a
    new pressure measurement. This specific class is the abstract parent of
    every CivetCallback"""
    def __init__(self, civet: Civet):
        self.civet: Civet = civet

    async def pulse(self, pressure_kpa: float):
        """This method is triggered everytime a new pressure reading is
        obtained

        Args:
            pressure_kpa: read pressure, in kPa"""
        raise NotImplementedError

    def cleanup(self):
        """This method is triggered when the connection with the civet gets
        terminated"""
        pass

class Dummy(CivetCallback):
    """The dummy callback does nothing"""
    async def pulse(self, pressure_kpa: float):
        pass

class PrintToStdout(CivetCallback):
    """Prints the current pressure to stdout"""
    async def pulse(self, pressure_kpa: float):
        print(f"[Civet] {pressure_kpa:5.1f}\r",
              end="",
              flush=True)
